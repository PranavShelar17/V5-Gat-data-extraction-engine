"""SQLAlchemy ORM model registry for ACIS V6 (all 21 tables)."""

from app.database.base import Base
from app.models.admin_cadastral import District, Parcel, ParcelOwner, State, Taluka, Village
from app.models.evidence_gcp import BoundaryEvidence, GroundControlPoint, ImagerySource
from app.models.geometry_topology import ParcelGeometryVersion, PlanarEdge, PlanarVertex
from app.models.governance import (
    AlgorithmConfig,
    AuditLog,
    HumanReview,
    ProcessingJob,
    User,
    ValidationResult,
    VillageSeam,
)
from app.models.ingestion import IngestionBatch, IngestionRejection
from app.models.planar_topology_v4 import (
    GeometryQualityIssueRow,
    ParcelAdjacencyRow,
    ParcelFaceRelationshipRow,
    PlanarGraphRun,
    TopologyIssueRow,
    VillageSeamSegmentRow,
)

__all__ = [
    "Base",
    "State",
    "District",
    "Taluka",
    "Village",
    "Parcel",
    "ParcelOwner",
    "ParcelGeometryVersion",
    "PlanarVertex",
    "PlanarEdge",
    "GroundControlPoint",
    "ImagerySource",
    "BoundaryEvidence",
    "VillageSeam",
    "AlgorithmConfig",
    "ProcessingJob",
    "ValidationResult",
    "User",
    "HumanReview",
    "AuditLog",
    "IngestionBatch",
    "IngestionRejection",
    "PlanarGraphRun",
    "ParcelFaceRelationshipRow",
    "ParcelAdjacencyRow",
    "GeometryQualityIssueRow",
    "TopologyIssueRow",
    "VillageSeamSegmentRow",
]
