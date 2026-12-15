"""Data integrity, SQLite read-only safety, versioning, and PII protection tests."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from shapely.geometry import MultiPolygon, Polygon

from app.core.config import REPO_ROOT, get_settings
from app.core.logging import RedactingFilter
from app.ingestion.base import RawFeatureRecord, SourceFileError, SourceMetadata, compute_file_sha256
from app.ingestion.pipeline import ingest_feature_batch
from app.ingestion.sqlite_reader import inspect_sqlite_source, iter_sqlite_features
from app.models.admin_cadastral import ParcelOwner
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.governance import HumanReview, User, ValidationResult
from app.services.geometry_versions import create_geometry_version


def test_sqlite_read_only_and_zero_byte_rejection():
    zero_byte_sqlite = REPO_ROOT / "SoilPilot_Pune_District_Data" / "soilpilot_cadastral.sqlite"
    if zero_byte_sqlite.exists():
        with pytest.raises(SourceFileError):
            inspect_sqlite_source(zero_byte_sqlite)

    active_sqlite = get_settings().resolved_legacy_sqlite_path()
    sha_before = compute_file_sha256(active_sqlite)
    meta = inspect_sqlite_source(active_sqlite)
    recs = list(iter_sqlite_features(active_sqlite, limit=3, include_owners=True))
    sha_after = compute_file_sha256(active_sqlite)

    assert sha_before == sha_after
    assert meta.extra_meta["read_only_mode"] is True
    assert len(recs) == 3


def test_version_lineage_immutability_rejections_and_pii_safety(db_session, caplog):
    valid_poly = Polygon([(74.51, 18.13), (74.511, 18.13), (74.511, 18.131), (74.51, 18.131), (74.51, 18.13)])
    bad_bowtie = "POLYGON((74.50 18.10, 74.51 18.11, 74.51 18.10, 74.50 18.11, 74.50 18.10))"
    secret_holder = "SECRET_TEST_FARMER_NAME_9988"
    secret_khata = "KHATA_998877"

    records = [
        RawFeatureRecord(
            source_feature_ref="test:1",
            village_giscode="TEST_BAR_001",
            village_code="001",
            village_name_en="TestVillage",
            village_name_mr=None,
            taluka_code="13",
            taluka_name="Baramati",
            district_code="27",
            district_name="Pune",
            state_code="27",
            state_name="Maharashtra",
            gat_no="55",
            survey_no="55",
            plot_id=None,
            parcel_kind="SQLITE_GAT",
            recorded_area_ha=1.2,
            pot_kharaba_ha=0.0,
            legacy_sqlite_field_id=999999,
            source_crs="EPSG:4326",
            legacy_wkt_crs_hint=None,
            raw_geometry=valid_poly,
            source_authority="AUTHORITATIVE_VECTOR",
            stage="RAW_BHUNAKSHA",
            owners=[{"holder_name": secret_holder, "khata_no": secret_khata, "holder_order": 1}],
        ),
        RawFeatureRecord(
            source_feature_ref="test:2",
            village_giscode="TEST_BAR_001",
            village_code="001",
            village_name_en="TestVillage",
            village_name_mr=None,
            taluka_code="13",
            taluka_name="Baramati",
            district_code="27",
            district_name="Pune",
            state_code="27",
            state_name="Maharashtra",
            gat_no="56",
            survey_no="56",
            plot_id=None,
            parcel_kind="SQLITE_GAT",
            recorded_area_ha=1.0,
            pot_kharaba_ha=0.0,
            legacy_sqlite_field_id=999998,
            source_crs="EPSG:4326",
            legacy_wkt_crs_hint=None,
            raw_geometry=bad_bowtie,
            source_authority="AUTHORITATIVE_VECTOR",
            stage="RAW_BHUNAKSHA",
            owners=[],
        ),
    ]
    meta = SourceMetadata(
        source_path="memory://unit_test",
        source_filename="unit_test.geojson",
        source_format="GEOJSON",
        file_size_bytes=128,
        sha256="a" * 64,
        declared_crs="EPSG:4326",
    )

    with caplog.at_level(logging.INFO):
        res = ingest_feature_batch(db_session, meta, records)
        # Re-running identical batch must be strictly idempotent (zero duplicates)
        res_rerun = ingest_feature_batch(db_session, meta, records)

    assert res.status == "PARTIAL"
    assert res.accepted_count == 1
    assert res.newly_imported_count == 1
    assert res.already_existing_count == 0
    assert res.rejected_count == 1
    assert res.owners_imported_count == 1
    assert res_rerun.newly_imported_count == 0
    assert res_rerun.already_existing_count == 1
    assert res_rerun.owners_imported_count == 0
    assert db_session.query(ParcelGeometryVersion).filter_by(stage="RAW_BHUNAKSHA").count() == 1
    assert db_session.query(ParcelOwner).count() == 1

    raw_meta = db_session.query(ParcelGeometryVersion).filter_by(stage="RAW_BHUNAKSHA").one().metadata_json
    assert raw_meta["declared_crs_raw"] == "EPSG:4326"
    assert raw_meta["interpreted_crs"] == "EPSG:4326"

    # Altered raw geometry on same parcel must flag LINEAGE_HASH_CONFLICT without overwriting RAW_BHUNAKSHA
    shifted_poly = Polygon([(74.51, 18.13), (74.512, 18.13), (74.512, 18.131), (74.51, 18.131), (74.51, 18.13)])
    conflict_rec = [
        RawFeatureRecord(
            source_feature_ref="test:1_conflict",
            village_giscode="TEST_BAR_001",
            village_code="001",
            village_name_en="TestVillage",
            village_name_mr=None,
            taluka_code="13",
            taluka_name="Baramati",
            district_code="27",
            district_name="Pune",
            state_code="27",
            state_name="Maharashtra",
            gat_no="55",
            survey_no="55",
            plot_id=None,
            parcel_kind="SQLITE_GAT",
            recorded_area_ha=1.2,
            pot_kharaba_ha=0.0,
            legacy_sqlite_field_id=999999,
            source_crs="EPSG:4326",
            legacy_wkt_crs_hint=None,
            raw_geometry=shifted_poly,
            source_authority="AUTHORITATIVE_VECTOR",
            stage="RAW_BHUNAKSHA",
            owners=[],
        )
    ]
    res_conflict = ingest_feature_batch(db_session, meta, conflict_rec)
    assert res_conflict.hash_conflict_count == 1
    assert res_conflict.rejected_count == 1
    assert db_session.query(ParcelGeometryVersion).filter_by(stage="RAW_BHUNAKSHA").count() == 1

    Path(res_conflict.report_path).unlink(missing_ok=True)
    if res_conflict.rejected_path:
        Path(res_conflict.rejected_path).unlink(missing_ok=True)

    Path(res_rerun.report_path).unlink(missing_ok=True)
    if res_rerun.rejected_path:
        Path(res_rerun.rejected_path).unlink(missing_ok=True)

    # PII must never appear in report JSON, rejection JSON, logs, or owner repr
    report_txt = Path(res.report_path).read_text(encoding="utf-8")
    assert secret_holder not in report_txt
    assert secret_khata not in report_txt
    assert secret_holder not in caplog.text
    owner_row = db_session.query(ParcelOwner).first()
    assert owner_row is not None
    assert secret_holder not in repr(owner_row)

    # RedactingFilter protects logs if sensitive keys are logged
    rf = RedactingFilter()
    assert "holder_name=***REDACTED***" in rf.sanitize(f"holder_name={secret_holder}")
    assert "***REDACTED***" in rf.sanitize("postgresql+psycopg://acis_admin:TopSecret123@127.0.0.1:5436/acis_v6")

    # Adding CANDIDATE_ALIGNED must keep RAW_BHUNAKSHA intact and block unapproved HUMAN_APPROVED
    from app.validation.crs_validator import transform_to_dual_crs
    raw_ver = db_session.query(ParcelGeometryVersion).filter_by(stage="RAW_BHUNAKSHA").one()
    dual = transform_to_dual_crs(valid_poly, source_crs_input="EPSG:4326", target_utm_epsg=32643)
    cand_ver = create_geometry_version(
        db_session,
        parcel_id=raw_ver.parcel_id,
        stage="CANDIDATE_ALIGNED",
        geom_wgs84=dual.geom_wgs84,
        geom_utm=dual.geom_utm,
        source_dataset="unit_test",
        source_feature_id="test:1",
        source_crs_original="EPSG:4326",
        target_utm_epsg=32643,
        area_sqm=12000.0,
        source_authority="AI_ALIGNED",
        source_hash="b" * 64,
    )
    assert cand_ver.is_current is True
    assert db_session.query(ParcelGeometryVersion).filter_by(parcel_id=raw_ver.parcel_id).count() == 2

    with pytest.raises(PermissionError):
        create_geometry_version(
            db_session,
            parcel_id=raw_ver.parcel_id,
            stage="HUMAN_APPROVED",
            geom_wgs84=dual.geom_wgs84,
            geom_utm=dual.geom_utm,
            source_dataset="unit_test",
            source_feature_id="test:1",
            source_crs_original="EPSG:4326",
            target_utm_epsg=32643,
            area_sqm=dual.area_sqm,
            source_authority="AI_ALIGNED",
            source_hash="c" * 64,
        )

    # Promoting with an explicit qa_approver HumanReview decision succeeds
    reviewer = User(username="qa_test_user", password_hash="not_used", role="qa_approver")
    db_session.add(reviewer)
    db_session.flush()
    val_row = ValidationResult(village_id=raw_ver.parcel.village_id, validation_status="VISUALLY_ALIGNED")
    db_session.add(val_row)
    db_session.flush()
    rev = HumanReview(val_id=val_row.val_id, parcel_id=raw_ver.parcel_id, assigned_to=reviewer.user_id, decision="APPROVED")
    db_session.add(rev)
    db_session.flush()
    app_ver = create_geometry_version(
        db_session,
        parcel_id=raw_ver.parcel_id,
        stage="HUMAN_APPROVED",
        geom_wgs84=dual.geom_wgs84,
        geom_utm=dual.geom_utm,
        source_dataset="unit_test",
        source_feature_id="test:1",
        source_crs_original="EPSG:4326",
        target_utm_epsg=32643,
        area_sqm=dual.area_sqm,
        source_authority="MANUAL_BENCHMARK",
        source_hash="d" * 64,
        approved_review_id=rev.review_id,
    )
    assert app_ver.review_status == "APPROVED"

    # Cleanup generated test JSON artifacts cleanly
    Path(res.report_path).unlink(missing_ok=True)
    if res.rejected_path:
        Path(res.rejected_path).unlink(missing_ok=True)
