"""FastAPI Vector Tile (MVT) Endpoints (ACIS V6 Subphase 6.3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.auth import ALL_ROLES, AuthenticatedReviewer, get_db, require_roles
from app.services.tile_service import generate_mvt_tile, get_village_bounds_wgs84

router = APIRouter(prefix="/api/v1/tiles", tags=["ACIS V6 Vector Tiles"])

_MVT_HEADERS = {
    "Cache-Control": "private, max-age=60",
    "X-ACIS-PII-Excluded": "true",
}


@router.get("/{layer}/{z}/{x}/{y}.mvt")
@router.get("/{layer}/{z}/{x}/{y}.pbf")
def get_vector_tile(
    layer: str,
    z: int,
    x: int,
    y: int,
    village_id: int | None = Query(default=None, ge=1),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> Response:
    """Serve a read-only PostGIS Mapbox Vector Tile (.mvt / .pbf) for the given layer and XYZ."""
    payload = generate_mvt_tile(db, layer=layer, z=z, x=x, y=y, village_id=village_id)
    return Response(
        content=payload,
        media_type="application/vnd.mapbox-vector-tile",
        headers=_MVT_HEADERS,
    )


@router.get("/villages/{village_id}/bounds")
def village_bounds(
    village_id: int,
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> dict:
    """Return WGS84 bounding box for zooming MapLibre to a selected village."""
    return get_village_bounds_wgs84(db, village_id)
