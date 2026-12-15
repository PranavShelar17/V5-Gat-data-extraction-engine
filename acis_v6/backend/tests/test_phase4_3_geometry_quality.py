"""Phase 4.3 Synthetic & Real-Village Tests for Module 2 (Geometry Quality Engine)."""

from __future__ import annotations

import hashlib

from shapely.geometry import LineString, MultiPolygon, Polygon, box

from app.database.session import session_scope
from app.gis.geometry_quality import (
    QualityParcelInput,
    evaluate_parcel_geometries,
    evaluate_village_geometry_quality,
)
from app.gis.raw_geometry import RejectedRawRecord, load_village_raw_parcels


def test_clean_parcel_has_zero_issues_and_zero_mutation():
    clean_poly = box(450000, 2005000, 450100, 2005100)  # 10,000 sqm = 1.00 Ha
    orig_wkb_hash = hashlib.sha256(clean_poly.wkb).hexdigest()
    rep = evaluate_parcel_geometries(
        [QualityParcelInput(parcel_id=1, gat_no="10", geom_utm=clean_poly, recorded_area_ha=1.0)],
        village_code="272500130317999999",
        village_name_en="CleanSynthetic",
    )
    assert rep.total_parcels_checked == 1
    assert rep.clean_parcel_count == 1
    assert rep.issue_count == 0
    assert hashlib.sha256(clean_poly.wkb).hexdigest() == orig_wkb_hash


def test_all_13_synthetic_quality_categories_detected_without_repair():
    # Prepare synthetic defect inputs covering every single required check category
    bowtie = Polygon([(450000, 2005000), (450050, 2005050), (450050, 2005000), (450000, 2005050), (450000, 2005000)])
    # Zero-area degenerate triangle (collinear points)
    zero_area_poly = Polygon([(450000, 2005000), (450010, 2005000), (450020, 2005000), (450000, 2005000)])
    # Needle spike (<0.5 deg) + duplicate tiny segment
    spike_poly = Polygon(
        [(450100, 2005000), (450100.002, 2005000), (450200, 2005000), (450250, 2005000.2), (450200, 2005010), (450100, 2005010), (450100, 2005000)]
    )
    # MultiPolygon + hole
    hole_poly = Polygon(
        [(450300, 2005000), (450400, 2005000), (450400, 2005100), (450300, 2005100), (450300, 2005000)],
        [[(450340, 2005040), (450345, 2005040), (450345, 2005045), (450340, 2005045), (450340, 2005040)]],
    )
    multi_poly = MultiPolygon([hole_poly, box(450420, 2005000, 450460, 2005040)])
    dup_box = box(450500, 2005000, 450600, 2005100)
    # Tiny 5 sqm parcel with 1.0 Ha recorded (triggers both small polygon & critical area mismatch)
    collapsed_box = box(450620, 2005000, 450622, 2005002.5)
    # Outlier parcel shifted 25 km away
    outlier_box = box(475000, 2030000, 475100, 2030100)
    # Unclosed / invalid polygon (non-self-intersection invalidity, e.g. disconnected hole outside shell)
    bad_hole_poly = Polygon(
        [(450700, 2005000), (450750, 2005000), (450750, 2005050), (450700, 2005050), (450700, 2005000)],
        [[(450800, 2005000), (450810, 2005000), (450810, 2005010), (450800, 2005010), (450800, 2005000)]],
    )

    inputs = [
        QualityParcelInput(1, "1", bowtie),
        QualityParcelInput(2, "2", None),
        QualityParcelInput(3, "3", LineString([(450000, 2005000), (450010, 2005010)])),
        QualityParcelInput(4, "4", zero_area_poly),
        QualityParcelInput(5, "5", spike_poly),
        QualityParcelInput(6, "6", multi_poly),
        QualityParcelInput(7, "7", dup_box, recorded_area_ha=1.0),
        QualityParcelInput(8, "7", dup_box, recorded_area_ha=1.0),  # Duplicate geom + duplicate Gat ID
        QualityParcelInput(9, "9", collapsed_box, recorded_area_ha=1.0),
        QualityParcelInput(10, "10", outlier_box, recorded_area_ha=1.0),
        QualityParcelInput(11, "11", bad_hole_poly),
    ]
    rej = [
        RejectedRawRecord(
            rejection_id=99,
            batch_id="test",
            source_feature_ref="sqlite:fields:99",
            village_ref="Synth",
            gat_ref="99",
            reason_code="INVALID_GEOMETRY",
            reason_detail="INVALID_GEOMETRY: Ring Self-intersection[74.5 18.1]",
            raw_wkt_excerpt=None,
        )
    ]

    rep = evaluate_parcel_geometries(inputs, rejected_records=rej, village_code="SYNTH_01", village_name_en="Synth")
    expected_categories = {
        "SELF_INTERSECTION",
        "INVALID_POLYGON",
        "EMPTY_GEOMETRY",
        "UNEXPECTED_GEOM_TYPE",
        "ZERO_AREA_GEOMETRY",
        "INVALID_OR_SPIKE_RING",
        "UNEXPECTED_MULTIPART",
        "UNUSUAL_INTERNAL_HOLES",
        "DUPLICATE_GEOMETRY",
        "DUPLICATE_GAT_ID",
        "EXTREMELY_SMALL_POLYGON",
        "SUSPICIOUS_AREA_CHANGE",
        "COORDINATE_OUTLIER",
    }
    assert expected_categories.issubset(set(rep.issues_by_category.keys()))
    # Bowtie and invalid polygons MUST NOT be repaired in place
    assert not bowtie.is_valid
    assert not bad_hole_poly.is_valid


def test_real_baramati_quality_benchmarks_read_only():
    with session_scope() as session:
        ambi = load_village_raw_parcels(session, village_name_en="Ambi_Khurd")
        chand = load_village_raw_parcels(session, village_name_en="Chandgudewadi")
        naroli = load_village_raw_parcels(session, village_name_en="Naroli")
        mmkh = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")

    rep_ambi = evaluate_village_geometry_quality(ambi)
    rep_chand = evaluate_village_geometry_quality(chand)
    rep_naroli = evaluate_village_geometry_quality(naroli)
    rep_mmkh = evaluate_village_geometry_quality(mmkh)

    # Ambi_Khurd Gat 801 (0.0260 sqm collapsed shard) must be caught cleanly
    assert any(
        i.gat_no == "801" and i.issue_category == "EXTREMELY_SMALL_POLYGON" and i.severity == "HIGH"
        for i in rep_ambi.issues
    )
    # Chandgudewadi Gat 369 & 370 (8.37 sqm / 9.48 sqm vs 0.80 / 1.645 Ha recorded) must trigger CRITICAL area mismatch
    assert any(
        i.gat_no == "369" and i.issue_category == "SUSPICIOUS_AREA_CHANGE" and i.severity == "CRITICAL"
        for i in rep_chand.issues
    )
    assert any(
        i.gat_no == "370" and i.issue_category == "EXTREMELY_SMALL_POLYGON" and i.severity == "HIGH"
        for i in rep_chand.issues
    )
    # Naroli rejected self-intersection Gat 113 surfaced cleanly alongside 191 valid parcels
    assert any(
        i.gat_no == "113" and i.issue_category == "SELF_INTERSECTION" and i.source_stage == "INGESTION_REJECTION"
        for i in rep_naroli.issues
    )
    assert rep_mmkh.total_parcels_checked == 222
