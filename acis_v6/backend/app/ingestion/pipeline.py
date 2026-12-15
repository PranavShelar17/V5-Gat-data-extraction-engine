"""Reusable 17-step geospatial ingestion orchestrator for ACIS V6 (zero silent drops, PII-safe logs)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
from typing import Iterable
import uuid

from geoalchemy2.shape import from_shape
from shapely.geometry import box
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.ingestion.base import RawFeatureRecord, SourceMetadata
from app.models.admin_cadastral import District, Parcel, ParcelOwner, State, Taluka, Village
from app.models.evidence_gcp import ImagerySource
from app.models.geometry_topology import ParcelGeometryVersion
from app.models.ingestion import IngestionBatch, IngestionRejection
from app.services.geometry_versions import create_geometry_version
from app.validation.crs_validator import CrsValidationError, transform_to_dual_crs
from app.validation.geometry_validator import (
    compute_geometry_sha256,
    parse_and_validate_geometry,
    validate_cadastral_identifiers,
)

logger = configure_logging()


@dataclass(frozen=True)
class BatchExecutionReport:
    """PII-free summary returned after every ingestion run."""

    batch_id: uuid.UUID
    status: str
    source_format: str
    source_filename: str
    total_features: int
    accepted_count: int
    rejected_count: int
    owners_imported_count: int
    report_path: str
    rejected_path: str | None
    newly_imported_count: int = 0
    already_existing_count: int = 0
    hash_conflict_count: int = 0


def _get_or_create_admin_hierarchy(session: Session, rec: RawFeatureRecord) -> Village:
    state = session.execute(select(State).where(State.state_code == rec.state_code)).scalar_one_or_none()
    if state is None:
        state = State(state_code=rec.state_code, state_name=rec.state_name, default_utm_epsg=32643)
        session.add(state)
        session.flush()

    district = session.execute(
        select(District).where(District.state_id == state.state_id, District.district_code == rec.district_code)
    ).scalar_one_or_none()
    if district is None:
        district = District(state_id=state.state_id, district_code=rec.district_code, district_name=rec.district_name)
        session.add(district)
        session.flush()

    taluka = session.execute(
        select(Taluka).where(Taluka.district_id == district.district_id, Taluka.taluka_code == rec.taluka_code)
    ).scalar_one_or_none()
    if taluka is None:
        taluka = Taluka(district_id=district.district_id, taluka_code=rec.taluka_code, taluka_name=rec.taluka_name)
        session.add(taluka)
        session.flush()

    village = session.execute(select(Village).where(Village.giscode == rec.village_giscode)).scalar_one_or_none()
    if village is None:
        village = Village(
            taluka_id=taluka.taluka_id,
            village_code=rec.village_code,
            village_name_en=rec.village_name_en,
            village_name_mr=rec.village_name_mr,
            giscode=rec.village_giscode,
            utm_epsg=32643,
        )
        session.add(village)
        session.flush()
    else:
        if (
            rec.village_name_en
            and rec.village_name_en != village.village_name_mr
            and (not village.village_name_en or village.village_name_en == village.village_name_mr)
        ):
            village.village_name_en = rec.village_name_en
        if not village.village_name_mr and rec.village_name_mr:
            village.village_name_mr = rec.village_name_mr
    return village


def ingest_feature_batch(
    session: Session,
    meta: SourceMetadata,
    records: Iterable[RawFeatureRecord],
    target_utm_epsg: int = 32643,
) -> BatchExecutionReport:
    """Validate and ingest raw vector records into staging/versioned PostGIS tables cleanly."""
    settings = get_settings()
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    settings.rejected_dir.mkdir(parents=True, exist_ok=True)

    batch = IngestionBatch(
        source_path=meta.source_path,
        source_filename=meta.source_filename,
        source_format=meta.source_format,
        source_sha256=meta.sha256,
        detected_crs=meta.declared_crs,
        target_crs=f"EPSG:{target_utm_epsg}",
        status="STARTED",
    )
    session.add(batch)
    session.flush()

    total = 0
    accepted = 0
    newly_imported = 0
    already_existing = 0
    hash_conflicts = 0
    rejected = 0
    owners_count = 0
    seen_keys: set[tuple[str, str, str, str]] = set()
    crs_warning_counts: dict[str, int] = {}
    rejection_records_json: list[dict] = []
    village_bounds_acc: dict[int, list[float]] = {}
    village_cache: dict[str, Village] = {}
    existing_parcel_index: dict[int, dict[tuple[str, str, str], tuple[int, dict[str, set[str]]]]] = {}

    for rec in records:
        total += 1
        # 1. Validate Gat/Village identifiers & intra-batch duplicate IDs
        ok_id, id_reason, _ = validate_cadastral_identifiers(
            rec.village_giscode,
            rec.gat_no,
            parcel_kind=rec.parcel_kind,
            plot_id=rec.plot_id,
            seen_keys=seen_keys,
        )
        if not ok_id:
            rejected += 1
            reason_code = (id_reason or "ID_ERROR").split(":", 1)[0]
            rej = IngestionRejection(
                batch_id=batch.batch_id,
                source_feature_ref=rec.source_feature_ref,
                village_ref=rec.village_name_en,
                gat_ref=rec.gat_no,
                reason_code=reason_code,
                reason_detail=id_reason or "Invalid identifier",
                raw_wkt_excerpt=str(rec.raw_geometry)[:180] if rec.raw_geometry is not None else None,
            )
            session.add(rej)
            rejection_records_json.append(
                {
                    "source_feature_ref": rec.source_feature_ref,
                    "village": rec.village_name_en,
                    "gat_no": rec.gat_no,
                    "reason_code": reason_code,
                    "reason_detail": id_reason,
                }
            )
            continue

        # 2. Parse & validate geometry (non-null, non-empty, Polygon/MultiPolygon, valid, area > 0)
        geom_check = parse_and_validate_geometry(rec.raw_geometry)
        if not geom_check.is_valid or geom_check.geom is None:
            rejected += 1
            reason_code = (geom_check.reason or "GEOM_ERROR").split(":", 1)[0]
            rej = IngestionRejection(
                batch_id=batch.batch_id,
                source_feature_ref=rec.source_feature_ref,
                village_ref=rec.village_name_en,
                gat_ref=rec.gat_no,
                reason_code=reason_code,
                reason_detail=geom_check.reason or "Invalid geometry",
                raw_wkt_excerpt=str(rec.raw_geometry)[:180] if rec.raw_geometry is not None else None,
            )
            session.add(rej)
            rejection_records_json.append(
                {
                    "source_feature_ref": rec.source_feature_ref,
                    "village": rec.village_name_en,
                    "gat_no": rec.gat_no,
                    "reason_code": reason_code,
                    "reason_detail": geom_check.reason,
                }
            )
            continue

        # 3. Validate CRS explicitly & project to dual CRS (EPSG:4326 + EPSG:32643)
        try:
            crs_res = transform_to_dual_crs(
                geom_check.geom,
                source_crs_input=rec.source_crs,
                target_utm_epsg=target_utm_epsg,
                allow_declared_legacy_wkt_crs=rec.legacy_wkt_crs_hint,
            )
            if crs_res.warning:
                crs_warning_counts[crs_res.warning] = crs_warning_counts.get(crs_res.warning, 0) + 1
        except CrsValidationError as exc:
            rejected += 1
            rej = IngestionRejection(
                batch_id=batch.batch_id,
                source_feature_ref=rec.source_feature_ref,
                village_ref=rec.village_name_en,
                gat_ref=rec.gat_no,
                reason_code="CRS_VALIDATION_ERROR",
                reason_detail=str(exc),
                raw_wkt_excerpt=str(rec.raw_geometry)[:180] if rec.raw_geometry is not None else None,
            )
            session.add(rej)
            rejection_records_json.append(
                {
                    "source_feature_ref": rec.source_feature_ref,
                    "village": rec.village_name_en,
                    "gat_no": rec.gat_no,
                    "reason_code": "CRS_VALIDATION_ERROR",
                    "reason_detail": str(exc),
                }
            )
            continue

        # 4. Persist admin hierarchy + parcel + immutable geometry version + PII-isolated owners
        village = village_cache.get(rec.village_giscode)
        if village is None:
            village = _get_or_create_admin_hierarchy(session, rec)
            village_cache[rec.village_giscode] = village
            v_index: dict[tuple[str, str, str], tuple[int, dict[str, set[str]]]] = {}
            existing_rows = session.execute(
                select(
                    Parcel.parcel_id,
                    Parcel.gat_no,
                    Parcel.parcel_kind,
                    Parcel.plot_id_norm,
                    ParcelGeometryVersion.stage,
                    ParcelGeometryVersion.source_hash,
                )
                .outerjoin(ParcelGeometryVersion, ParcelGeometryVersion.parcel_id == Parcel.parcel_id)
                .where(Parcel.village_id == village.village_id)
            ).all()
            for pid_row, g_row, k_row, pnorm_row, stg_row, hash_row in existing_rows:
                pkey = (g_row, k_row, pnorm_row)
                entry = v_index.setdefault(pkey, (int(pid_row), {}))
                if stg_row is not None and hash_row is not None:
                    entry[1].setdefault(str(stg_row), set()).add(str(hash_row))
            existing_parcel_index[village.village_id] = v_index

        minx, miny, maxx, maxy = crs_res.geom_wgs84.bounds
        acc = village_bounds_acc.get(village.village_id)
        if acc is None:
            village_bounds_acc[village.village_id] = [minx, miny, maxx, maxy]
        else:
            acc[0], acc[1], acc[2], acc[3] = min(acc[0], minx), min(acc[1], miny), max(acc[2], maxx), max(acc[3], maxy)

        plot_norm = (rec.plot_id or "").strip()
        gat_clean = str(rec.gat_no).strip()
        pkey = (gat_clean, rec.parcel_kind, plot_norm)
        v_map = existing_parcel_index[village.village_id]
        existing_entry = v_map.get(pkey)
        geom_hash = compute_geometry_sha256(crs_res.geom_wgs84)

        if existing_entry is None:
            parcel = Parcel(
                village_id=village.village_id,
                gat_no=gat_clean,
                survey_no=rec.survey_no,
                plot_id=rec.plot_id,
                plot_id_norm=plot_norm,
                parcel_kind=rec.parcel_kind,
                recorded_area_ha=Decimal(str(rec.recorded_area_ha)) if rec.recorded_area_ha is not None else None,
                pot_kharaba_ha=Decimal(str(rec.pot_kharaba_ha)) if rec.pot_kharaba_ha is not None else None,
                legacy_sqlite_field_id=rec.legacy_sqlite_field_id,
            )
            session.add(parcel)
            session.flush()
            parcel_id = int(parcel.parcel_id)

            # Owners inserted only on first creation (or kept separated from geometry summaries/logs)
            for o in rec.owners:
                session.add(
                    ParcelOwner(
                        parcel_id=parcel_id,
                        sub_survey_no=o.get("sub_survey_no"),
                        holder_name=o["holder_name"],
                        khata_no=o.get("khata_no"),
                        recorded_area=Decimal(str(o["recorded_area"])) if o.get("recorded_area") is not None else None,
                        pot_kharaba=Decimal(str(o["pot_kharaba"])) if o.get("pot_kharaba") is not None else None,
                        holder_order=int(o.get("holder_order") or 1),
                    )
                )
                owners_count += 1

            create_geometry_version(
                session,
                parcel_id=parcel_id,
                stage=rec.stage,
                geom_wgs84=crs_res.geom_wgs84,
                geom_utm=crs_res.geom_utm,
                source_dataset=meta.source_filename,
                source_feature_id=rec.source_feature_ref,
                source_crs_original=crs_res.source_crs,
                target_utm_epsg=target_utm_epsg,
                area_sqm=crs_res.area_sqm,
                source_authority=rec.source_authority,
                source_hash=geom_hash,
                batch_id=batch.batch_id,
                is_valid_geom=True,
                validation_status="UNVALIDATED",
                metadata_json={
                    "file_sha256": meta.sha256,
                    "declared_crs_raw": rec.source_crs,
                    "interpreted_crs": crs_res.source_crs,
                },
            )
            v_map[pkey] = (parcel_id, {rec.stage: {geom_hash}})
            newly_imported += 1
            accepted += 1
        else:
            parcel_id, stage_hashes_map = existing_entry
            existing_stage_hashes = stage_hashes_map.get(rec.stage, set())
            if geom_hash in existing_stage_hashes:
                # Strict hash-based idempotency: identical RAW geometry already stored
                already_existing += 1
                accepted += 1
            elif existing_stage_hashes:
                # Conflicting raw geometry hash detected on existing immutable stage
                hash_conflicts += 1
                rejected += 1
                detail = (
                    f"LINEAGE_HASH_CONFLICT: Parcel key {pkey} already has {rec.stage} "
                    f"with different geometry hash"
                )
                rej = IngestionRejection(
                    batch_id=batch.batch_id,
                    source_feature_ref=rec.source_feature_ref,
                    village_ref=rec.village_name_en,
                    gat_ref=rec.gat_no,
                    reason_code="LINEAGE_HASH_CONFLICT",
                    reason_detail=detail,
                    raw_wkt_excerpt=None,
                )
                session.add(rej)
                rejection_records_json.append(
                    {
                        "source_feature_ref": rec.source_feature_ref,
                        "village": rec.village_name_en,
                        "gat_no": rec.gat_no,
                        "reason_code": "LINEAGE_HASH_CONFLICT",
                        "reason_detail": detail,
                    }
                )
            else:
                create_geometry_version(
                    session,
                    parcel_id=parcel_id,
                    stage=rec.stage,
                    geom_wgs84=crs_res.geom_wgs84,
                    geom_utm=crs_res.geom_utm,
                    source_dataset=meta.source_filename,
                    source_feature_id=rec.source_feature_ref,
                    source_crs_original=crs_res.source_crs,
                    target_utm_epsg=target_utm_epsg,
                    area_sqm=crs_res.area_sqm,
                    source_authority=rec.source_authority,
                    source_hash=geom_hash,
                    batch_id=batch.batch_id,
                    is_valid_geom=True,
                    validation_status="UNVALIDATED",
                    metadata_json={
                        "file_sha256": meta.sha256,
                        "declared_crs_raw": rec.source_crs,
                        "interpreted_crs": crs_res.source_crs,
                    },
                )
                stage_hashes_map.setdefault(rec.stage, set()).add(geom_hash)
                newly_imported += 1
                accepted += 1

    # Update village bounding boxes
    for vid, b in village_bounds_acc.items():
        v_obj = session.get(Village, vid)
        if v_obj is not None:
            v_obj.bbox_geom = from_shape(box(*b), srid=4326)

    status = "IMPORTED" if rejected == 0 and accepted > 0 else ("PARTIAL" if accepted > 0 else "FAILED")
    summary_payload = {
        "batch_id": str(batch.batch_id),
        "source_filename": meta.source_filename,
        "source_format": meta.source_format,
        "source_sha256": meta.sha256,
        "declared_crs": meta.declared_crs,
        "target_crs": f"EPSG:{target_utm_epsg}",
        "total_features": total,
        "accepted_count": accepted,
        "newly_imported_count": newly_imported,
        "already_existing_count": already_existing,
        "hash_conflict_count": hash_conflicts,
        "rejected_count": rejected,
        "owners_imported_count": owners_count,
        "crs_warnings": sorted(crs_warning_counts.keys()),
        "crs_warning_counts": crs_warning_counts,
        "pii_exposed_in_report": False,
    }

    report_path = settings.reports_dir / f"{batch.batch_id}_summary.json"
    report_path.write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    rejected_path_str: str | None = None
    if rejection_records_json:
        rej_file = settings.rejected_dir / f"{batch.batch_id}_rejected.json"
        rej_file.write_text(json.dumps(rejection_records_json, indent=2), encoding="utf-8")
        rejected_path_str = str(rej_file)

    batch.total_features = total
    batch.accepted_count = accepted
    batch.rejected_count = rejected
    batch.status = status
    batch.summary_json = summary_payload
    session.flush()

    logger.info(
        "Ingestion batch=%s format=%s file=%s status=%s total=%d accepted=%d new=%d existing=%d rejected=%d",
        batch.batch_id,
        meta.source_format,
        meta.source_filename,
        status,
        total,
        accepted,
        newly_imported,
        already_existing,
        rejected,
    )

    return BatchExecutionReport(
        batch_id=batch.batch_id,
        status=status,
        source_format=meta.source_format,
        source_filename=meta.source_filename,
        total_features=total,
        accepted_count=accepted,
        rejected_count=rejected,
        owners_imported_count=owners_count,
        report_path=str(report_path),
        rejected_path=rejected_path_str,
        newly_imported_count=newly_imported,
        already_existing_count=already_existing,
        hash_conflict_count=hash_conflicts,
    )


def register_tiff_metadata(session: Session, meta: SourceMetadata) -> ImagerySource:
    """Record raster/GeoTIFF metadata into imagery_sources & ingestion_batches safely."""
    batch = IngestionBatch(
        source_path=meta.source_path,
        source_filename=meta.source_filename,
        source_format="TIFF",
        source_sha256=meta.sha256,
        detected_crs=meta.declared_crs,
        target_crs=meta.declared_crs or "EPSG:4326",
        total_features=1,
        accepted_count=1,
        rejected_count=0,
        status="IMPORTED",
        summary_json=meta.extra_meta,
    )
    session.add(batch)

    img = ImagerySource(
        provider="LOCAL_GEOTIFF",
        tile_uri=meta.source_path,
        resolution_m=Decimal(str(meta.extra_meta["pixel_scale"][0]))
        if meta.extra_meta.get("pixel_scale")
        else None,
    )
    session.add(img)
    session.flush()
    return img
