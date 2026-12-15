"""Phase 5.3 Verification Suite: Multi-Date Evidence, Canopy Shadow Masking & Non-Dilated WMS Recovery."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json

import cv2
from geoalchemy2.elements import WKTElement
import numpy as np
from pyproj import Transformer
import pytest
import shapely
from shapely.geometry import box
from sqlalchemy import text

from app.alignment.boundary_evidence import (
    ImageryObservation,
    ShadowMaskConfig,
    compute_multiscale_structural_edges,
    detect_canopy_shadow_and_landcover,
    evaluate_multidate_evidence,
    zhang_suen_thinning,
)
from app.alignment.gcp_ingestion import _tile2deg
from app.alignment.wms_recovery import (
    extract_nondilated_wms_corridors,
    persist_wms_corridors_and_evidence,
)
from app.core.config import ACIS_V6_ROOT, get_settings
from app.database.session import session_scope
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset
from app.ingestion.base import compute_file_sha256
from app.models.admin_cadastral import District, Parcel, State, Taluka, Village
from app.models.geometry_topology import ParcelGeometryVersion

_TO_WGS84 = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)


def _make_obs(
    rgb: np.ndarray,
    *,
    provider: str,
    acq_date: date | None,
    imagery_id: int | None = None,
    shift_px: tuple[float, float] | None = None,
) -> ImageryObservation:
    h, w = rgb.shape[:2]
    tl_lat, tl_lon = _tile2deg(185107, 117633, 18)
    br_lat, br_lon = _tile2deg(185108, 117634, 18)
    return ImageryObservation(
        provider=provider,
        acquisition_date=acq_date,
        imagery_id=imagery_id,
        zoom=18,
        x_min=185107,
        y_min=117633,
        x_max=185107,
        y_max=117633,
        tl_lon=tl_lon,
        tl_lat=tl_lat,
        br_lon=br_lon,
        br_lat=br_lat,
        rgb_uint8=rgb,
        valid_mask=np.ones((h, w), dtype=bool),
        registration_shift_px=shift_px,
        resolution_m=0.5674,
    )


def _make_synth_village_in_db(db_session, *, code: str, name: str) -> RawVillageDataset:
    st = State(state_code=code[-2:], state_name=f"State_{code}")
    db_session.add(st)
    db_session.flush()
    dt = District(state_id=st.state_id, district_code="01", district_name=f"Dist_{code}")
    db_session.add(dt)
    db_session.flush()
    tl = Taluka(district_id=dt.district_id, taluka_code="01", taluka_name=f"Tal_{code}")
    db_session.add(tl)
    db_session.flush()
    vl = Village(taluka_id=tl.taluka_id, village_code=code, village_name_en=name, giscode=code)
    db_session.add(vl)
    db_session.flush()

    ctxs: list[RawParcelContext] = []
    # Two adjacent parcels separated by a central 6 m corridor gap so WMS recovery sees a road void
    for gat, bnds in [
        ("101", (447000.0, 2005000.0, 447100.0, 2005200.0)),
        ("102", (447110.0, 2005000.0, 447210.0, 2005200.0)),
    ]:
        g_utm = box(*bnds)
        g_wgs = shapely.transform(g_utm, lambda c: np.column_stack(_TO_WGS84.transform(c[:, 0], c[:, 1])))
        sh = hashlib.sha256(g_wgs.wkb).hexdigest()
        p = Parcel(
            village_id=vl.village_id,
            gat_no=gat,
            parcel_kind="SQLITE_GAT",
            plot_id_norm="",
            recorded_area_ha=Decimal(str(round(g_utm.area / 10000.0, 4))),
        )
        db_session.add(p)
        db_session.flush()
        pgv = ParcelGeometryVersion(
            parcel_id=p.parcel_id,
            stage="RAW_BHUNAKSHA",
            version_no=1,
            is_current=True,
            geom_wgs84=WKTElement(g_wgs.wkt, srid=4326),
            geom_utm=WKTElement(g_utm.wkt, srid=32643),
            source_dataset="SYNTH_5_3",
            source_feature_id=f"{code}:{gat}",
            source_crs_original="EPSG:32643",
            target_utm_epsg=32643,
            area_sqm=Decimal(str(round(g_utm.area, 4))),
            is_valid_geom=True,
            source_authority="AUTHORITATIVE_VECTOR",
            source_hash=sh,
            validation_status="VALID",
            review_status="PENDING",
        )
        db_session.add(pgv)
        db_session.flush()
        ctxs.append(
            RawParcelContext(
                parcel_id=p.parcel_id,
                village_id=vl.village_id,
                village_code=code,
                village_name_en=name,
                village_name_mr=name,
                giscode=code,
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=pgv.geom_version_id,
                source_hash=sh,
                source_dataset="SYNTH_5_3",
                source_feature_id=f"{code}:{gat}",
                source_crs_original="EPSG:32643",
                declared_crs_raw="EPSG:32643",
                interpreted_crs="EPSG:32643",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=g_wgs,
                geom_utm=g_utm,
                measured_area_sqm=float(g_utm.area),
                perimeter_m=float(g_utm.length),
                recorded_area_ha=float(g_utm.area) / 10000.0,
            )
        )

    return RawVillageDataset(
        village_id=vl.village_id,
        village_code=code,
        village_name_en=name,
        village_name_mr=name,
        giscode=code,
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(ctxs),
        rejected_records=(),
        summary={},
    )


def test_multidate_evidence_verified_dates_unknown_dates_disagreement_and_immutability():
    """Verify temporal separation (dated vs undated cross-provider), disagreement detection & immutability."""
    # Date 1: persistent horizontal bund + temporary vertical crop furrow
    img1 = np.full((256, 256, 3), 140, dtype=np.uint8)
    img1[:, :, 1] = 165
    cv2.line(img1, (20, 128), (236, 128), (235, 225, 195), 4)  # Permanent stone/dirt bund at y=128
    cv2.line(img1, (90, 20), (90, 220), (50, 90, 45), 3)       # Transient crop furrow only in img1

    # Date 2: same permanent bund, NO crop furrow, plus a new transient line at x=180
    img2 = np.full((256, 256, 3), 135, dtype=np.uint8)
    img2[:, :, 1] = 150
    cv2.line(img2, (20, 128), (236, 128), (235, 225, 195), 4)
    cv2.line(img2, (180, 20), (180, 220), (245, 240, 210), 4)

    sha1_before = hashlib.sha256(img1.tobytes()).hexdigest()
    sha2_before = hashlib.sha256(img2.tobytes()).hexdigest()

    # Case A: Genuinely verified independent acquisition dates
    o1_d = _make_obs(img1, provider="SENTINEL_GEOTIFF", acq_date=date(2025, 1, 15), imagery_id=101)
    o2_d = _make_obs(img2, provider="PLANET_GEOTIFF", acq_date=date(2025, 4, 20), imagery_id=102)
    res_dated = evaluate_multidate_evidence([o1_d, o2_d])

    assert res_dated.dates_verified is True
    assert res_dated.temporal_status == "VERIFIED_INDEPENDENT_DATES"
    assert res_dated.imagery_ids_used == (101, 102)
    # Permanent bund at y=128 must score higher than transient furrow at x=90
    bund_score = float(res_dated.persistent_edge[125:132, 120:150].max())
    furrow_score = float(res_dated.persistent_edge[50:90, 88:93].max())
    assert bund_score > furrow_score * 1.5
    # Disagreement at transient lines x=90 / x=180 must be flagged (> 0)
    assert res_dated.disagreement_pct > 0.0
    assert float(res_dated.disagreement_map[50:90, 88:93].max()) > 0.25

    # Case B: Undated cross-provider cache (must NEVER falsely claim verified dates!)
    o1_u = _make_obs(img1, provider="GOOGLE_SATELLITE_CACHED", acq_date=None, imagery_id=201)
    o2_u = _make_obs(img2, provider="ESRI_WORLD_IMAGERY_CACHED", acq_date=None, imagery_id=202)
    res_undated = evaluate_multidate_evidence([o1_u, o2_u])
    assert res_undated.dates_verified is False
    assert res_undated.temporal_status == "CROSS_PROVIDER_UNKNOWN_DATES_UNVERIFIED_INDEPENDENCE"
    assert res_undated.acquisition_dates == (None, None)

    # Original arrays strictly unmodified
    assert hashlib.sha256(img1.tobytes()).hexdigest() == sha1_before
    assert hashlib.sha256(img2.tobytes()).hexdigest() == sha2_before


def test_canopy_shadow_water_road_separation_and_ambiguity_preservation():
    """Verify ExG canopy & cast shadow are isolated from exposed roads/water and ambiguity is preserved."""
    scene = np.full((256, 256, 3), 130, dtype=np.uint8)
    # Top-left quadrant: Dense bright green tree canopy (ExG high) + dark cast shadow beside it (~6-11 m)
    scene[20:70, 20:70] = (30, 145, 35)
    scene[68:100, 25:75] = (18, 22, 20)  # Cast tree shadow falling across bund at y=80
    cv2.line(scene, (25, 80), (75, 80), (62, 58, 52), 3)    # Shaded bund segment inside cast shadow
    cv2.line(scene, (76, 80), (220, 80), (210, 200, 170), 3)  # Sunlit bund segment

    # Bottom-left: Dark smooth water channel away from trees
    scene[160:220, 20:100] = (20, 32, 42)
    # Right strip: Neutral medium-grey paved road surface
    scene[30:230, 160:190] = (145, 145, 145)

    raw_edge, crop_sup, masked_edge, lc = compute_multiscale_structural_edges(scene, config=ShadowMaskConfig())

    # Canopy & cast-shadow detections fire accurately on tree + shadow zone
    assert bool(lc.canopy_mask[45, 45]) is True
    assert bool(lc.canopy_cast_shadow_mask[75, 45]) is True
    # Water & road cues separated cleanly from tree canopy
    assert bool(lc.water_cue_mask[190, 60]) is True
    assert bool(lc.canopy_mask[190, 60]) is False
    assert bool(lc.road_cue_mask[140, 175]) is True
    assert bool(lc.canopy_cast_shadow_mask[140, 175]) is False

    # Exposed sunlit bund segment at x=125..140 stays stronger than shadowed bund x=40..60
    assert float(masked_edge[78:83, 125:140].max()) > float(masked_edge[78:83, 40:60].max())
    # Ambiguity must preserve raw edge instead of silently deleting evidence under the shadow!
    assert bool(np.any(lc.ambiguous_mask[76:86, 30:70])) is True
    assert float(raw_edge[78:83, 40:60].max()) > 0.30


def test_nondilated_wms_corridor_extraction_classification_and_persistence(db_session):
    """Verify non-dilated WMS preserves exact pixel width without dilation bloat and persists cleanly."""
    ds = _make_synth_village_in_db(db_session, code="SYN53W", name="SynthWmsVillage")
    H, W = 500, 500
    wms_tan = np.zeros((H, W, 4), dtype=np.uint8)
    wms_def = np.zeros((H, W, 4), dtype=np.uint8)
    wms_plt = np.zeros((H, W, 4), dtype=np.uint8)

    # Construct an exact 10-pixel wide central gap inside tan village polygon aligned to ds bounds
    bnds = [p.geom_wgs84.bounds for p in ds.parcels]
    xmin, ymin, xmax, ymax = min(b[0] for b in bnds), min(b[1] for b in bnds), max(b[2] for b in bnds), max(b[3] for b in bnds)
    pad = 0.0012
    bx0, by0, bx1, by1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
    slon, slat = bx1 - bx0, by1 - by0

    def _to_px(lon: float, lat: float) -> tuple[int, int]:
        return int(round((lon - bx0) / slon * W)), int(round((by1 - lat) / slat * H))

    # Village interior cover
    v_tl = _to_px(xmin, ymax)
    v_br = _to_px(xmax, ymin)
    wms_tan[v_tl[1] : v_br[1] + 1, v_tl[0] : v_br[0] + 1] = (224, 224, 160, 224)
    wms_plt[v_tl[1] : v_br[1] + 1, v_tl[0] : v_br[0] + 1] = (0, 0, 96, 224)

    # Render parcel borders green in wms_def
    for p in ds.parcels:
        pts = np.array([_to_px(x, y) for x, y in p.geom_wgs84.exterior.coords], dtype=np.int32)
        cv2.polylines(wms_def, [pts], isClosed=True, color=(0, 224, 0, 255), thickness=2)

    bundle = extract_nondilated_wms_corridors(wms_def, wms_tan, wms_plt, ds, triple_sha256="a" * 64)
    assert bundle.wms_available is True
    assert bundle.calibration is not None and bundle.calibration.hit_rate_after >= 0.85
    assert len(bundle.features) >= 1

    road_feats = [f for f in bundle.features if f.parcel_kind in ("ROAD", "CANAL", "PUBLIC_UNNUMBERED")]
    assert len(road_feats) >= 1
    # Gap between 447100 and 447110 minus green 2px border is <= 10.5 m (legacy dilate inflated corridors)
    assert max(f.mean_width_m for f in road_feats) <= 12.0

    # Persist into DB (idempotent check)
    s1 = persist_wms_corridors_and_evidence(db_session, ds, bundle)
    assert s1.polygons_inserted >= 1
    assert s1.evidence_lines_inserted >= 1
    s2 = persist_wms_corridors_and_evidence(db_session, ds, bundle)
    assert s2.polygons_inserted == 0
    assert s2.polygons_reused == s1.polygons_inserted
    assert s2.evidence_lines_skipped_dup == s1.evidence_lines_inserted

    # Verify RAW_BHUNAKSHA SQLITE_GAT remained untouched while WMS_RECOVERED used RASTER_RECOVERED authority
    wms_rows = db_session.execute(
        text(
            "SELECT pgv.stage, pgv.source_authority FROM parcel_geometry_versions pgv "
            "JOIN parcels p ON pgv.parcel_id = p.parcel_id WHERE p.village_id = :vid ORDER BY pgv.stage"
        ),
        {"vid": ds.village_id},
    ).all()
    assert any(r[0] == "WMS_RECOVERED" and r[1] == "RASTER_RECOVERED" for r in wms_rows)
    assert sum(1 for r in wms_rows if r[0] == "RAW_BHUNAKSHA") == 2


def test_zhang_suen_thinning_converges_cleanly():
    """Verify fast vectorized Zhang-Suen preserves single-pixel skeleton connectivity without dilation."""
    mask = np.zeros((40, 60), dtype=np.uint8)
    mask[16:22, 8:52] = 1
    skel = zhang_suen_thinning(mask, max_iters=15)
    assert int(skel.sum()) >= 35
    assert int(skel[16:22, 25].sum()) <= 2


def test_live_117_village_evidence_wms_and_epistemic_isolation():
    """Verify full 117-village Phase 5.3 persisted outputs & untouched protected baselines."""
    settings = get_settings()
    rep_json = ACIS_V6_ROOT / "data" / "reports" / "phase5_3_evidence_and_wms_summary.json"
    assert rep_json.exists()
    rep = json.loads(rep_json.read_text(encoding="utf-8"))
    assert rep["villages_processed"] == 117
    assert rep["sqlite_unchanged"] is True
    assert rep["mmkh_archive_unchanged"] is True
    assert rep["sqlite_gat_unchanged"] is True
    assert rep["raw_bhunaksha_unchanged"] is True
    assert rep["human_approved_unchanged"] is True
    assert "Malegaon_Khurd" in rep["missing_wms_villages"]
    assert rep["pinglewasti_idempotency_pass2"]["wms_polygons_inserted"] == 0
    assert rep["pinglewasti_idempotency_pass2"]["evidence_inserted"] == {
        k: 0 for k in rep["pinglewasti_idempotency_pass2"]["evidence_inserted"]
    }

    with session_scope() as s:
        raw_cnt = int(
            s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'RAW_BHUNAKSHA'")).scalar_one()
        )
        wms_cnt = int(
            s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'WMS_RECOVERED'")).scalar_one()
        )
        app_cnt = int(
            s.execute(text("SELECT COUNT(*) FROM parcel_geometry_versions WHERE stage = 'HUMAN_APPROVED'")).scalar_one()
        )
        rtk_cnt = int(
            s.execute(text("SELECT COUNT(*) FROM ground_control_points WHERE source IN ('RTK_GNSS', 'SURVEY_RECORD')")).scalar_one()
        )
        ver_md = int(
            s.execute(text("SELECT COUNT(*) FROM boundary_evidence WHERE evidence_class = 'VERIFIED_MULTIDATE_BUND'")).scalar_one()
        )
        ev_total = int(s.execute(text("SELECT COUNT(*) FROM boundary_evidence")).scalar_one())

        assert raw_cnt == 51922
        assert wms_cnt > 1000
        assert app_cnt == 0
        assert rtk_cnt == 0
        # Zero XYZ cache tiles have acquisition dates, so zero rows may falsely claim VERIFIED_MULTIDATE_BUND!
        assert ver_md == 0
        assert ev_total > 5000
        assert compute_file_sha256(settings.resolved_legacy_sqlite_path()).upper() == (
            "1BD15DCCF1AEB92BC88B13CE311686B4F2F874D86708D2C344A6D8AC75DDB437"
        )
