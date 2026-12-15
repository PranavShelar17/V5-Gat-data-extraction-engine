"""Coordinate precision, zero-snap invariants, and dynamic UTM zone resolution.

STRICT PHASE 4 POLICY:
- Original RAW_BHUNAKSHA coordinates are NEVER moved, snapped, or clustered.
- Precision rounding (e.g. 1e-6 m) is used solely to build deterministic hash keys.
- Distance and area calculations always use an appropriate projected metric CRS.
"""

from __future__ import annotations

import math

NO_MOVE_SNAP_TOLERANCE_M: float = 0.0
COORD_HASH_PRECISION: int = 6  # 1e-6 m key hashing only; zero geometry mutation


def resolve_utm_epsg(lon_deg: float, lat_deg: float = 18.0) -> int:
    """Resolve WGS84 UTM EPSG dynamically from geographic coordinates.

    Examples:
        - Pune / Baramati (~74.5 E, 18.1 N) -> EPSG:32643 (Zone 43N: 72..78 E)
        - Nagpur / Eastern Maharashtra (~79.1 E, 21.1 N) -> EPSG:32644 (Zone 44N: 78..84 E)
    """
    if not (-180.0 <= lon_deg <= 180.0 and -90.0 <= lat_deg <= 90.0):
        raise ValueError(f"Coordinates outside WGS84 bounds: lon={lon_deg}, lat={lat_deg}")
    zone = int(math.floor((lon_deg + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat_deg >= 0.0 else 32700) + zone


def canonical_coord_key(x: float, y: float, precision: int = COORD_HASH_PRECISION) -> tuple[float, float]:
    """Return rounded key for vertex lookup WITHOUT altering stored float coordinates."""
    return (round(float(x), precision), round(float(y), precision))
