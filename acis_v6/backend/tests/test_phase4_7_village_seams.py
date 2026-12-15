"""Phase 4.7 Synthetic & Real-Village Seam Tests for Module 7 (Village Seam Analysis)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from pathlib import Path

import pytest
from shapely.geometry import box

from app.database.session import session_scope
from app.gis.adjacency import build_village_adjacency
from app.gis.planar_graph import build_village_planar_graph
from app.gis.raw_geometry import RawParcelContext, RawVillageDataset, load_village_raw_parcels
from app.gis.village_seams import (
    VILLAGE_SEAMS_ALGORITHM_VERSION,
    V5SeamReference,
    analyze_taluka_seams,
    analyze_village_seam,
    build_village_border_bundle,
    load_v5_seam_baselines,
    load_v5_village_audits,
)


def _synth_village(vid: int, code: str, name: str, boxes: list[tuple[int, str, tuple[float, float, float, float]]]) -> RawVillageDataset:
    parcels = []
    for pid, gat, bnds in boxes:
        geom = box(*bnds)
        sh = hashlib.sha256(geom.wkb).hexdigest()
        parcels.append(
            RawParcelContext(
                parcel_id=pid,
                village_id=vid,
                village_code=code,
                village_name_en=name,
                village_name_mr=name,
                giscode=code,
                gat_no=gat,
                parcel_kind="SQLITE_GAT",
                geom_version_id=pid * 10,
                source_hash=sh,
                source_dataset="SYNTH",
                source_feature_id=f"s:{pid}",
                source_crs_original="EPSG:4326",
                declared_crs_raw="EPSG:4326",
                interpreted_crs="EPSG:4326",
                stored_utm_epsg=32643,
                resolved_metric_epsg=32643,
                geom_wgs84=geom,
                geom_utm=geom,
                measured_area_sqm=float(geom.area),
                perimeter_m=float(geom.length),
                recorded_area_ha=float(geom.area) / 10000.0,
            )
        )
    return RawVillageDataset(
        village_id=vid,
        village_code=code,
        village_name_en=name,
        village_name_mr=name,
        giscode=code,
        resolved_metric_epsg=32643,
        algorithm_version="test",
        loaded_at_utc=datetime.now(timezone.utc),
        parcels=tuple(parcels),
        rejected_records=(),
        summary={},
    )


def test_synthetic_seams_shared_overlap_gap_corridor_and_gcp_verification():
    ds_a = _synth_village(1, "V01", "VillageA", [(1, "1", (450000, 2005000, 450100, 2005100))])
    # B touches A cleanly along x=450100 (100 m exact SHARED_EDGE)
    ds_b = _synth_village(2, "V02", "VillageB", [(2, "2", (450100, 2005000, 450200, 2005100))])
    # C overlaps A by 25 x 20 = 500 sqm AND shares duplicate top boundary segment along y=2005100
    ds_c = _synth_village(3, "V03", "VillageC", [(3, "3", (450075, 2005080, 450125, 2005100))])
    # D sits 4.0 m north of A -> BORDER_GAP + ENDPOINT_MISMATCH + DISCONNECTED_SEGMENT
    ds_d = _synth_village(4, "V04", "VillageD", [(4, "4", (450010, 2005104, 450090, 2005150))])
    # E sits 130 m east of B -> WIDE_CORRIDOR_SEPARATION (e.g. canal/river belt)
    ds_e = _synth_village(5, "V05", "VillageE", [(5, "5", (450330, 2005000, 450400, 2005100))])

    bundles = {}
    for ds, gcp in [(ds_a, 0), (ds_b, 0), (ds_c, 0), (ds_d, 4), (ds_e, 4)]:
        g = build_village_planar_graph(ds)
        adj = build_village_adjacency(g)
        bundles[ds.village_name_en] = build_village_border_bundle(ds, g, adj, gcp_count=gcp)

    v5_refs = {
        ("VillageA", "VillageC"): V5SeamReference("VillageA", "VillageC", "OK", "OK", 20.0, 0.0, 0.0, True),
        ("VillageA", "VillageB"): V5SeamReference("VillageA", "VillageB", "OK", "OK", 100.0, 0.50, 0.0, False),
    }

    # 1. Clean shared border without GCPs -> geometrically consistent yet UNVERIFIED_NO_GCP
    seam_ab = analyze_village_seam(bundles["VillageA"], bundles["VillageB"], v5_seams=v5_refs)
    assert seam_ab.algorithm_version == VILLAGE_SEAMS_ALGORITHM_VERSION
    assert pytest.approx(seam_ab.shared_len_m, rel=1e-6) == 100.0
    assert seam_ab.overlap_sqm == 0.0
    assert seam_ab.geometric_consistency_status == "CONSISTENT_SHARED_EDGE"
    assert seam_ab.has_ground_control_reference is False
    assert seam_ab.positional_accuracy_status == "UNVERIFIED_NO_GCP"
    assert "FLAG_NO_GROUND_CONTROL_REFERENCE" in seam_ab.diagnostic_flags
    assert seam_ab.v5_comparison_diagnosis == "PURE_V5_ALIGNMENT_ARTIFACT"
    assert seam_ab.ownership_arbitration_status == "NOT_ARBITRATED_RAW_PRESERVED"

    # 2. Overlap + duplicate boundary + V5 clipping masking raw conflict
    seam_ac = analyze_village_seam(bundles["VillageA"], bundles["VillageC"], v5_seams=v5_refs)
    assert seam_ac.geometric_consistency_status == "OVERLAP_CONFLICT"
    assert pytest.approx(seam_ac.overlap_sqm, rel=1e-6) == 500.0
    assert len(seam_ac.border_overlap_pairs) == 1
    assert seam_ac.duplicate_segment_count >= 1
    assert seam_ac.v5_comparison_diagnosis == "V5_CLIPPING_MASKED_RAW_CONFLICT"

    # 3. 4 m border gap + endpoint mismatch
    seam_ad = analyze_village_seam(bundles["VillageA"], bundles["VillageD"])
    assert seam_ad.geometric_consistency_status == "BORDER_GAP_DETECTED"
    assert pytest.approx(seam_ad.min_separation_m, abs=1e-4) == 4.0
    assert any(s.segment_type == "BORDER_GAP" for s in seam_ad.segments)
    assert seam_ad.endpoint_mismatch_m > 1.0

    # 4. 130 m corridor separation + GCP verified pair when both sides have GCPs
    seam_be = analyze_village_seam(bundles["VillageB"], bundles["VillageE"])
    assert seam_be.geometric_consistency_status == "WIDE_CORRIDOR_SEPARATION"
    assert pytest.approx(seam_be.min_separation_m, abs=1e-4) == 130.0
    assert "FLAG_WIDE_CANAL_OR_RIVER_CORRIDOR" in seam_be.diagnostic_flags

    seam_de = analyze_village_seam(bundles["VillageD"], bundles["VillageE"])
    assert seam_de.has_ground_control_reference is True
    assert seam_de.positional_accuracy_status == "GCP_VERIFIED"
    assert "FLAG_NO_GROUND_CONTROL_REFERENCE" not in seam_de.diagnostic_flags


def test_real_baramati_historical_seam_benchmarks_read_only():
    root = Path(r"c:\Users\Admin\Desktop\gat data exction as per taluk")
    v5_seams = load_v5_seam_baselines(root / "Baramati_V5_Aligned_2026-12-10" / "V5_Reports" / "Baramati_V5_Seam_Validation_Report.csv")
    v5_audits = load_v5_village_audits(
        root / "Baramati_V5_Aligned_2026-12-10" / "V5_Reports" / "Baramati_V5_Village_Accuracy_Audit.csv",
        root / "SoilPilot_Pune_District_Data" / "05_AI_Ground_Alignment" / "outputs" / "Baramati_117_AI_Alignment_Audit.csv",
    )

    names = [
        "Jalgaon_KP",
        "Sayambachiwadi",
        "Karhati",
        "Jalgaon_Supe",
        "Late",
        "Malwadi_Late",
        "Karanje",
        "Waghalwadi",
        "Malegaon_Khurd",
        "Baramati_Rural",
    ]
    bundles = {}
    with session_scope() as session:
        for vn in names:
            ds = load_village_raw_parcels(session, village_name_en=vn)
            g = build_village_planar_graph(ds)
            adj = build_village_adjacency(g)
            bundles[vn] = build_village_border_bundle(
                ds,
                g,
                adj,
                gcp_count=0,
                has_visual_benchmark=(vn == "Malegaon_Khurd"),
                reference_source="USER_MANUAL_KMZ_BENCHMARK" if vn == "Malegaon_Khurd" else "NO_INDEPENDENT_GCP",
            )

    # 1. Jalgaon_KP <-> Sayambachiwadi: major RAW source conflict (~12.90 Ha raw overlap)
    s_jks = analyze_village_seam(bundles["Jalgaon_KP"], bundles["Sayambachiwadi"], v5_seams=v5_seams, v5_audits=v5_audits)
    assert s_jks.geometric_consistency_status == "OVERLAP_CONFLICT"
    assert s_jks.overlap_ha > 10.0
    assert s_jks.v5_comparison_diagnosis == "RAW_SOURCE_CONFLICT"
    assert len(s_jks.border_overlap_pairs) >= 1
    assert s_jks.positional_accuracy_status == "UNVERIFIED_NO_GCP"

    # 2. Karhati <-> Jalgaon_Supe: raw ~15.82 Ha overlap masked by V5 clipping
    s_kjs = analyze_village_seam(bundles["Karhati"], bundles["Jalgaon_Supe"], v5_seams=v5_seams, v5_audits=v5_audits)
    assert s_kjs.overlap_ha > 14.0
    assert s_kjs.v5_comparison_diagnosis == "V5_CLIPPING_MASKED_RAW_CONFLICT"

    # 3. Late <-> Malwadi_Late: clean raw shared border (~2,711 m, 0.0 Ha overlap) broken by V5 BFS alignment
    s_lm = analyze_village_seam(bundles["Late"], bundles["Malwadi_Late"], v5_seams=v5_seams, v5_audits=v5_audits)
    assert s_lm.overlap_ha == 0.0
    assert s_lm.shared_len_m > 2500.0
    assert s_lm.geometric_consistency_status == "CONSISTENT_SHARED_EDGE"
    assert s_lm.v5_comparison_diagnosis == "PURE_V5_ALIGNMENT_ARTIFACT"

    # 4. Karanje <-> Waghalwadi: ~130 m Nira river/canal belt gap
    s_kw = analyze_village_seam(bundles["Karanje"], bundles["Waghalwadi"], v5_seams=v5_seams, v5_audits=v5_audits)
    assert s_kw.geometric_consistency_status == "WIDE_CORRIDOR_SEPARATION"
    assert 120.0 <= s_kw.min_separation_m <= 145.0
    assert s_kw.v5_comparison_diagnosis == "MISSING_CORRIDOR_OR_BFS_DRIFT"

    # 5. Malegaon_Khurd <-> Baramati_Rural: distinguishes visual benchmark from verified RTK GCP
    s_mb = analyze_village_seam(bundles["Malegaon_Khurd"], bundles["Baramati_Rural"], v5_seams=v5_seams, v5_audits=v5_audits)
    assert s_mb.has_ground_control_reference is False
    assert s_mb.positional_accuracy_status == "VISUAL_REFERENCE_ONLY_ONE_SIDE"
    assert "FLAG_NO_GROUND_CONTROL_REFERENCE" in s_mb.diagnostic_flags
