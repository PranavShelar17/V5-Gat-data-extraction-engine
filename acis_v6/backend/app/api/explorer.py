"""Read-Only FastAPI Routes for Geography Hierarchy, Village Details & Parcel Explorer (Phase 6.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import ALL_ROLES, AuthenticatedReviewer, get_db, require_roles
from app.schemas.explorer import (
    GeographyTreeResponse,
    ParcelDetailResponse,
    ParcelSearchResponse,
    VillageDetailResponse,
)
from app.services.explorer_service import (
    get_geography_tree,
    get_parcel_detail,
    get_village_detail,
    search_parcels,
)

router = APIRouter(prefix="/api/v1", tags=["ACIS V6 Geography & Parcel Explorer"])


@router.get("/geography/tree", response_model=GeographyTreeResponse)
def geography_tree(
    district_id: int | None = Query(default=None, ge=1),
    taluka_id: int | None = Query(default=None, ge=1),
    village_search: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> GeographyTreeResponse:
    """Return District -> Taluka -> Village hierarchy with live parcel counts (zero PII)."""
    return get_geography_tree(
        db,
        district_id=district_id,
        taluka_id=taluka_id,
        village_search=village_search,
        limit=limit,
        offset=offset,
    )


@router.get("/villages/{village_id}", response_model=VillageDetailResponse)
def village_detail(
    village_id: int,
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> VillageDetailResponse:
    """Return detailed live statistics and quality breakdown for a village."""
    return get_village_detail(db, village_id)


@router.get("/parcels/search", response_model=ParcelSearchResponse)
def parcels_search(
    gat_no: str | None = Query(default=None, max_length=40),
    village_id: int | None = Query(default=None, ge=1),
    parcel_kind: str | None = Query(
        default=None,
        pattern="^(SQLITE_GAT|SPLIT_GAT|ROAD|CANAL|RIVER|PUBLIC_UNNUMBERED)$",
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> ParcelSearchResponse:
    """Paginated Gat number search preserving village context (zero PII)."""
    return search_parcels(
        db,
        gat_no=gat_no,
        village_id=village_id,
        parcel_kind=parcel_kind,
        limit=limit,
        offset=offset,
    )


@router.get("/parcels/{parcel_id}/detail", response_model=ParcelDetailResponse)
def parcel_detail(
    parcel_id: int,
    _: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> ParcelDetailResponse:
    """Return full non-sensitive parcel lineage, quality issues, adjacencies, and topology issues."""
    return get_parcel_detail(db, parcel_id)
