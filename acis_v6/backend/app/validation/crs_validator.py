"""Explicit CRS detection, plausibility checks, and pyproj transformations for ACIS V6.

Never blindly assumes EPSG:4326 and never assigns a CRS merely to force an import.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pyproj import CRS, Transformer
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry


class CrsValidationError(ValueError):
    """Raised when source CRS is missing, invalid, or contradicts coordinate values."""


@dataclass(frozen=True)
class CrsTransformResult:
    """Explicit dual-CRS output (WGS84 storage + local metric UTM projection)."""

    source_crs: str
    target_utm_epsg: int
    geom_wgs84: MultiPolygon
    geom_utm: MultiPolygon
    area_sqm: float
    centroid_lon: float
    centroid_lat: float
    warning: str | None = None


def parse_crs_explicit(crs_input: Any) -> CRS:
    """Parse CRS string/EPSG strictly; fail loudly if absent or unparseable."""
    if crs_input is None or str(crs_input).strip() == "":
        raise CrsValidationError("Missing source CRS metadata; refusing to guess CRS.")
    try:
        return CRS.from_user_input(crs_input)
    except Exception as exc:
        raise CrsValidationError(f"Unparseable source CRS {crs_input!r}: {exc}") from exc


def coordinates_match_crs(
    geom: BaseGeometry,
    crs: CRS,
    include_bounds: bool = True,
) -> tuple[bool, str | None, str | None]:
    """Verify coordinate bounds match the declared CRS units (degrees vs meters).

    Returns (matches, detailed_reason_with_bounds, canonical_code_summary).
    """
    minx, miny, maxx, maxy = geom.bounds
    if crs.is_geographic:
        if -180.0 <= minx <= maxx <= 180.0 and -90.0 <= miny <= maxy <= 90.0:
            return True, None, None
        canonical = f"GEOGRAPHIC_CRS_OUT_OF_RANGE: Geographic CRS {crs.to_string()} has out-of-range coordinate bounds"
        return False, f"{canonical}: {geom.bounds}", canonical
    if crs.is_projected:
        # Geographic degree coordinates mistakenly tagged as projected UTM/meters
        if 60.0 <= minx <= maxx <= 95.0 and 5.0 <= miny <= maxy <= 40.0:
            canonical = (
                f"LEGACY_CRS_MISMATCH_DEGREES_IN_PROJECTED: Coordinates are geographic degrees (EPSG:4326) "
                f"despite declared projected CRS {crs.to_string()}"
            )
            return False, f"{canonical}: {geom.bounds}", canonical
        return True, None, None
    return True, None, None


def check_maharashtra_plausibility(geom_wgs84: BaseGeometry) -> tuple[bool, str | None]:
    """Verify geographic coordinates fall within plausible Maharashtra bounds."""
    minx, miny, maxx, maxy = geom_wgs84.bounds
    if not (72.0 <= minx <= maxx <= 81.5 and 15.0 <= miny <= maxy <= 22.8):
        return (
            False,
            f"WGS84 bounds {geom_wgs84.bounds} outside plausible Maharashtra extent (72..81.5E, 15..22.8N)",
        )
    return True, None


def to_multipolygon(geom: BaseGeometry) -> MultiPolygon:
    """Normalize Polygon into MultiPolygon without modifying vertex coordinates."""
    if isinstance(geom, MultiPolygon):
        return geom
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    raise ValueError(f"Expected Polygon or MultiPolygon, got {geom.geom_type}")


def transform_to_dual_crs(
    geom: BaseGeometry,
    source_crs_input: Any,
    target_utm_epsg: int = 32643,
    allow_declared_legacy_wkt_crs: str | None = None,
) -> CrsTransformResult:
    """Validate source CRS and explicitly transform geometry into EPSG:4326 and UTM."""
    declared_crs = parse_crs_explicit(source_crs_input)
    matches, mismatch_reason, canonical_reason = coordinates_match_crs(geom, declared_crs)
    warning: str | None = None

    effective_crs = declared_crs
    if not matches:
        if allow_declared_legacy_wkt_crs is not None:
            fallback_crs = parse_crs_explicit(allow_declared_legacy_wkt_crs)
            ok_fallback, _, _ = coordinates_match_crs(geom, fallback_crs)
            if ok_fallback:
                effective_crs = fallback_crs
                warning = (
                    f"{canonical_reason}; resolved explicitly to "
                    f"{fallback_crs.to_string()} -> EPSG:{target_utm_epsg}"
                )
            else:
                raise CrsValidationError(mismatch_reason or "CRS mismatch")
        else:
            raise CrsValidationError(mismatch_reason or "CRS mismatch")

    wgs84_crs = CRS.from_epsg(4326)
    utm_crs = CRS.from_epsg(target_utm_epsg)

    if effective_crs != wgs84_crs:
        to_wgs84 = Transformer.from_crs(effective_crs, wgs84_crs, always_xy=True)
        geom_wgs84_raw = shapely.transform(geom, to_wgs84.transform, interleaved=False)
    else:
        geom_wgs84_raw = geom

    plausible, msg = check_maharashtra_plausibility(geom_wgs84_raw)
    if not plausible:
        raise CrsValidationError(msg or "Implausible geographic extent")

    to_utm = Transformer.from_crs(wgs84_crs, utm_crs, always_xy=True)
    geom_utm_raw = shapely.transform(geom_wgs84_raw, to_utm.transform, interleaved=False)

    geom_wgs84_mp = to_multipolygon(geom_wgs84_raw)
    geom_utm_mp = to_multipolygon(geom_utm_raw)
    centroid = geom_wgs84_mp.centroid

    return CrsTransformResult(
        source_crs=effective_crs.to_string(),
        target_utm_epsg=target_utm_epsg,
        geom_wgs84=geom_wgs84_mp,
        geom_utm=geom_utm_mp,
        area_sqm=float(geom_utm_mp.area),
        centroid_lon=float(centroid.x),
        centroid_lat=float(centroid.y),
        warning=warning,
    )
