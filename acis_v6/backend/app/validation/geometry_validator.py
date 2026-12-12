"""Geometry, polygon validity, and cadastral identifier validation helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib

from shapely import wkt as shapely_wkt
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity


@dataclass(frozen=True)
class GeometryCheckResult:
    """Non-destructive geometry inspection result."""

    is_valid: bool
    reason: str | None
    geom: BaseGeometry | None


def compute_geometry_sha256(geom: BaseGeometry) -> str:
    """Compute stable SHA-256 hash over WKB bytes for lineage auditing."""
    return hashlib.sha256(geom.wkb).hexdigest()


def parse_and_validate_geometry(wkt_or_geom: str | BaseGeometry | None) -> GeometryCheckResult:
    """Check non-null, non-empty, polygon type, positive area, and topological validity."""
    if wkt_or_geom is None:
        return GeometryCheckResult(False, "NULL_GEOMETRY: Geometry is None", None)

    if isinstance(wkt_or_geom, str):
        stripped = wkt_or_geom.strip()
        if not stripped:
            return GeometryCheckResult(False, "EMPTY_GEOMETRY: Geometry WKT string is blank", None)
        try:
            geom = shapely_wkt.loads(stripped)
        except Exception as exc:
            return GeometryCheckResult(False, f"PARSE_ERROR: {exc}", None)
    else:
        geom = wkt_or_geom

    if geom.is_empty:
        return GeometryCheckResult(False, "EMPTY_GEOMETRY: Geometry has no coordinates", None)

    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        return GeometryCheckResult(
            False,
            f"UNSUPPORTED_GEOM_TYPE: Expected Polygon/MultiPolygon, got {geom.geom_type}",
            None,
        )

    if not geom.is_valid:
        return GeometryCheckResult(False, f"INVALID_GEOMETRY: {explain_validity(geom)}", geom)

    if geom.area <= 0:
        return GeometryCheckResult(False, "ZERO_AREA_GEOMETRY: Polygon area <= 0", geom)

    return GeometryCheckResult(True, None, geom)


def validate_cadastral_identifiers(
    village_code: str | None,
    gat_no: str | None,
    parcel_kind: str = "SQLITE_GAT",
    plot_id: str | None = None,
    seen_keys: set[tuple[str, str, str, str]] | None = None,
) -> tuple[bool, str | None, tuple[str, str, str, str] | None]:
    """Validate mandatory village & Gat identifiers and detect intra-batch duplicates."""
    v_clean = (village_code or "").strip()
    g_clean = (gat_no or "").strip()
    p_clean = (plot_id or "").strip()
    if not v_clean:
        return False, "MISSING_VILLAGE_ID: village_code / giscode is required", None
    if not g_clean:
        return False, "MISSING_GAT_ID: gat_no is blank or missing", None

    key = (v_clean, g_clean, parcel_kind, p_clean)
    if seen_keys is not None:
        if key in seen_keys:
            return False, f"DUPLICATE_GAT_ID: Duplicate cadastral key {key}", key
        seen_keys.add(key)

    return True, None, key
