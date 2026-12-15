"""Phase 4.8 Idempotent PostGIS Persistence Engine (ACIS V6).

Persists Phase 4.3–4.7 NO-MOVE analytical topology, adjacency, quality, sliver,
and cross-village seam results cleanly into PostgreSQL/PostGIS while strictly protecting:
- Authoritative RAW_BHUNAKSHA geometries (never overwritten or repaired)
- Existing legacy/Phase-3 records (idempotent runs via deterministic run_hash)
- Human approval states (never promotes analytical rows to HUMAN_APPROVED)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import uuid

from geoalchemy2.elements import WKTElement
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.gis.adjacency import VillageAdjacencyReport
from app.gis.geometry_quality import VillageQualityReport
from app.gis.planar_graph import VillagePlanarGraph
from app.gis.raw_geometry import RawVillageDataset
from app.gis.sliver_detector import VillageSliverReport
from app.gis.topology_issues import VillageTopologyIssuesReport
from app.gis.village_seams import TalukaSeamAnalysisReport
from app.models.geometry_topology import PlanarEdge, PlanarVertex
from app.models.governance import AuditLog, ProcessingJob, VillageSeam
from app.models.planar_topology_v4 import (
    GeometryQualityIssueRow,
    ParcelAdjacencyRow,
    ParcelFaceRelationshipRow,
    PlanarGraphRun,
    TopologyIssueRow,
    VillageSeamSegmentRow,
)

PERSISTENCE_ALGORITHM_VERSION = "v6_phase4_persistence_1.0"


@dataclass(frozen=True)
class PersistedVillageRunSummary:
    """Summary of persisted Phase 4 entities for a single village run."""

    run_id: uuid.UUID
    village_id: int
    village_code: str
    run_hash: str
    reused_existing: bool
    vertices_written: int
    edges_written: int
    face_links_written: int
    adjacencies_written: int
    quality_issues_written: int
    topology_issues_written: int


@dataclass(frozen=True)
class PersistedTalukaSeamSummary:
    """Summary of persisted Phase 4.7 cross-village seams and segments."""

    run_id: uuid.UUID
    run_hash: str
    reused_existing: bool
    seams_upserted: int
    segments_written: int


def _wkt(geom, srid: int = 32643) -> WKTElement:
    return WKTElement(geom.wkt, srid=srid)


def _dec(val: float | int | None, places: int = 4) -> Decimal | None:
    if val is None:
        return None
    q = Decimal(10) ** -places
    return Decimal(str(val)).quantize(q)


def compute_village_run_hash(
    dataset: RawVillageDataset,
    quality: VillageQualityReport,
    graph: VillagePlanarGraph,
    adjacency: VillageAdjacencyReport,
    topology: VillageTopologyIssuesReport,
    sliver: VillageSliverReport,
) -> str:
    """Deterministic compound SHA-256 fingerprint across all Phase 4.2–4.6 results."""
    payload = (
        f"{PERSISTENCE_ALGORITHM_VERSION}|{dataset.village_code}|{graph.graph_hash}|"
        f"{adjacency.adjacency_hash}|{topology.report_hash}|{sliver.report_hash}|"
        f"{quality.issue_count}:{quality.algorithm_version}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def persist_village_phase4_bundle(
    session: Session,
    dataset: RawVillageDataset,
    *,
    quality: VillageQualityReport,
    graph: VillagePlanarGraph,
    adjacency: VillageAdjacencyReport,
    topology: VillageTopologyIssuesReport,
    sliver: VillageSliverReport,
    source_stage: str = "RAW_BHUNAKSHA",
    runtime_sec: float | None = None,
) -> PersistedVillageRunSummary:
    """Atomically & idempotently persist a village's full Phase 4 analytical state."""
    if graph.snap_precision_m != 0.0:
        raise ValueError(f"Refusing non-NO-MOVE graph persistence (snap_precision_m={graph.snap_precision_m})")
    if source_stage not in ("RAW_BHUNAKSHA", "PLANAR_RAW", "CANDIDATE_ALIGNED"):
        raise ValueError(f"Unsupported analytical source_stage={source_stage!r}")

    run_hash = compute_village_run_hash(dataset, quality, graph, adjacency, topology, sliver)
    srid = int(graph.metric_epsg or 32643)

    existing = session.execute(
        select(PlanarGraphRun).where(
            PlanarGraphRun.village_id == dataset.village_id,
            PlanarGraphRun.run_scope == "VILLAGE",
            PlanarGraphRun.source_stage == source_stage,
            PlanarGraphRun.algorithm_version == PERSISTENCE_ALGORITHM_VERSION,
            PlanarGraphRun.run_hash == run_hash,
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.status == "SUCCEEDED":
            return PersistedVillageRunSummary(
                run_id=existing.run_id,
                village_id=dataset.village_id,
                village_code=dataset.village_code,
                run_hash=run_hash,
                reused_existing=True,
                vertices_written=0,
                edges_written=0,
                face_links_written=0,
                adjacencies_written=0,
                quality_issues_written=0,
                topology_issues_written=0,
            )
        # Clean up stale FAILED attempt via cascade
        session.execute(delete(PlanarGraphRun).where(PlanarGraphRun.run_id == existing.run_id))
        session.flush()

    job = ProcessingJob(
        scope_type="VILLAGE",
        scope_id=dataset.village_code,
        status="RUNNING",
    )
    session.add(job)
    session.flush()

    run_row = PlanarGraphRun(
        job_id=job.job_id,
        village_id=dataset.village_id,
        run_scope="VILLAGE",
        source_stage=source_stage,
        metric_epsg=srid,
        snap_tolerance_m=Decimal("0.000000"),
        algorithm_version=PERSISTENCE_ALGORITHM_VERSION,
        run_hash=run_hash,
        vertex_count=graph.vertex_count,
        edge_count=graph.edge_count,
        face_count=graph.face_count,
        dangling_edge_count=graph.dangling_edge_count,
        component_count=graph.component_count,
        adjacency_pair_count=adjacency.adjacency_pair_count,
        quality_issue_count=quality.issue_count,
        topology_issue_count=0,
        status="RUNNING",
        runtime_sec=_dec(runtime_sec, 3),
        metadata_json={
            "village_name_en": dataset.village_name_en,
            "planar_graph_version": graph.algorithm_version,
            "adjacency_version": adjacency.algorithm_version,
            "quality_version": quality.algorithm_version,
            "topology_version": topology.algorithm_version,
            "sliver_version": sliver.algorithm_version,
            "max_input_vertex_shift_m": graph.max_input_vertex_shift_m,
        },
    )
    session.add(run_row)
    session.flush()

    parcel_map = {p.parcel_id: p for p in dataset.parcels}
    lineage_map = {lin.parcel_id: lin for lin in graph.source_parcels}

    # 1. Planar Vertices (orig == curr strictly 0.0 m shift)
    v_rows: list[PlanarVertex] = []
    for v in graph.vertices:
        pt = Point(v.x, v.y)
        v_rows.append(
            PlanarVertex(
                village_id=dataset.village_id,
                graph_run_id=run_row.run_id,
                coord_key=f"{v.coord_key[0]:.6f},{v.coord_key[1]:.6f}",
                version_tag="PLANAR_RAW",
                orig_pt_utm=_wkt(pt, srid),
                curr_pt_utm=_wkt(pt, srid),
                degree=v.degree,
                is_junction=v.is_junction,
                is_seam_vertex=False,
                incident_parcel_count=len(v.incident_parcel_ids),
                is_high_degree_suspect=v.is_high_degree_suspect,
            )
        )
    if v_rows:
        session.add_all(v_rows)
        session.flush()
    vid_to_db = {v.vertex_id: v_row.vertex_id for v, v_row in zip(graph.vertices, v_rows)}

    # 2. Planar Edges
    e_rows: list[PlanarEdge] = []
    for e in graph.edges:
        left_pid = e.left_parcel_ids[0] if len(e.left_parcel_ids) == 1 else None
        right_pid = e.right_parcel_ids[0] if len(e.right_parcel_ids) == 1 else None
        if left_pid is not None and left_pid not in parcel_map:
            left_pid = None
        if right_pid is not None and right_pid not in parcel_map:
            right_pid = None
        e_type = "VILLAGE_SEAM" if e.boundary_type == "VILLAGE_PERIMETER" else "PARCEL_BOUNDARY"
        e_rows.append(
            PlanarEdge(
                village_id=dataset.village_id,
                graph_run_id=run_row.run_id,
                start_vertex_id=vid_to_db[e.start_vertex_id],
                end_vertex_id=vid_to_db[e.end_vertex_id],
                left_parcel_id=left_pid,
                right_parcel_id=right_pid,
                edge_type=e_type,
                edge_length_m=_dec(e.length_m, 4),
                edge_hash=e.edge_hash,
                is_shared=e.is_shared,
                is_dangling=e.is_dangling,
                is_short_suspect=e.is_short_suspect,
                boundary_type=e.boundary_type,
                source_provenance_json={
                    "planar_edge_id": e.edge_id,
                    "left_parcel_ids": list(e.left_parcel_ids),
                    "right_parcel_ids": list(e.right_parcel_ids),
                    "left_geom_version_ids": list(e.left_geom_version_ids),
                    "right_geom_version_ids": list(e.right_geom_version_ids),
                    "provenance_parcel_ids": list(e.provenance_parcel_ids),
                },
                geom_utm=_wkt(e.geom, srid),
            )
        )
    if e_rows:
        session.add_all(e_rows)
        session.flush()

    # 3. Many-to-Many Parcel Face Relationships (including ENCLOSED_GAP_FACE with parcel_id=None)
    face_by_idx = {f.face_id: f for f in graph.faces}
    face_rows: list[ParcelFaceRelationshipRow] = []
    seen_face_parcel: set[tuple[int, int | None]] = set()
    for link in graph.face_parcel_links:
        if link.parcel_id not in parcel_map:
            continue
        f_obj = face_by_idx[link.face_id]
        key = (link.face_id, link.parcel_id)
        if key in seen_face_parcel:
            continue
        seen_face_parcel.add(key)
        face_rows.append(
            ParcelFaceRelationshipRow(
                graph_run_id=run_row.run_id,
                face_index=link.face_id,
                village_id=dataset.village_id,
                parcel_id=link.parcel_id,
                geom_version_id=link.geom_version_id,
                gat_no=link.gat_no,
                source_hash=link.source_hash,
                face_role=link.face_role,
                edge_ids_json=list(f_obj.boundary_edge_ids),
                covering_parcel_ids_json=list(f_obj.covering_parcel_ids),
                area_sqm=_dec(f_obj.area_sqm, 4),
                perimeter_m=_dec(f_obj.perimeter_m, 4),
                parcel_area_share_pct=_dec(link.parcel_area_share_pct, 4),
                face_hash=f_obj.face_hash,
                geom_utm=_wkt(f_obj.geom, srid),
            )
        )
    for f_obj in graph.faces:
        if f_obj.role == "ENCLOSED_GAP_FACE" and (f_obj.face_id, None) not in seen_face_parcel:
            seen_face_parcel.add((f_obj.face_id, None))
            face_rows.append(
                ParcelFaceRelationshipRow(
                    graph_run_id=run_row.run_id,
                    face_index=f_obj.face_id,
                    village_id=dataset.village_id,
                    parcel_id=None,
                    geom_version_id=None,
                    gat_no=None,
                    source_hash=None,
                    face_role=f_obj.role,
                    edge_ids_json=list(f_obj.boundary_edge_ids),
                    covering_parcel_ids_json=[],
                    area_sqm=_dec(f_obj.area_sqm, 4),
                    perimeter_m=_dec(f_obj.perimeter_m, 4),
                    parcel_area_share_pct=None,
                    face_hash=f_obj.face_hash,
                    geom_utm=_wkt(f_obj.geom, srid),
                )
            )
    if face_rows:
        session.add_all(face_rows)

    # 4. Edge-Derived Parcel Adjacencies (zero near-misses)
    adj_rows: list[ParcelAdjacencyRow] = []
    for ae in adjacency.edges:
        if ae.parcel_id_a not in parcel_map or ae.parcel_id_b not in parcel_map:
            continue
        adj_rows.append(
            ParcelAdjacencyRow(
                graph_run_id=run_row.run_id,
                parcel_a_id=ae.parcel_id_a,
                parcel_b_id=ae.parcel_id_b,
                village_a_id=dataset.village_id,
                village_b_id=dataset.village_id,
                geom_version_a_id=ae.geom_version_id_a,
                geom_version_b_id=ae.geom_version_id_b,
                gat_no_a=ae.gat_no_a,
                gat_no_b=ae.gat_no_b,
                source_hash_a=ae.source_hash_a,
                source_hash_b=ae.source_hash_b,
                adjacency_type=ae.relationship_type,
                shared_edge_count=ae.shared_edge_count,
                shared_boundary_len_m=_dec(ae.shared_boundary_len_m, 4),
                overlap_area_sqm=_dec(ae.overlap_area_sqm, 4),
                edge_ids_json=list(ae.shared_edge_ids),
                touch_vertex_ids_json=list(ae.touch_vertex_ids),
                overlap_face_ids_json=list(ae.overlap_face_ids),
                is_cross_village=False,
            )
        )
    if adj_rows:
        session.add_all(adj_rows)

    # 5. Geometry Quality Issues
    q_rows: list[GeometryQualityIssueRow] = []
    seen_q_keys: set[tuple[int | None, str, str, str]] = set()
    for iss in quality.issues:
        pid = iss.parcel_id if (iss.parcel_id is not None and iss.parcel_id in parcel_map) else None
        qk = (pid, iss.gat_no if pid is None else "", iss.issue_category, iss.source_stage)
        if qk in seen_q_keys:
            continue
        seen_q_keys.add(qk)
        p_ctx = parcel_map.get(pid) if pid is not None else None
        q_rows.append(
            GeometryQualityIssueRow(
                graph_run_id=run_row.run_id,
                village_id=dataset.village_id,
                parcel_id=pid,
                source_geom_version_id=p_ctx.geom_version_id if p_ctx is not None else None,
                source_hash=p_ctx.source_hash if p_ctx is not None else None,
                gat_no=iss.gat_no,
                issue_category=iss.issue_category,
                severity=iss.severity,
                source_stage=iss.source_stage,
                metric_value=_dec(iss.metric_value, 4),
                diagnostic_msg=iss.diagnostic_msg,
                recommended_action=iss.recommended_action,
                algorithm_version=quality.algorithm_version,
                review_status="UNREVIEWED",
                issue_geom_utm=_wkt(p_ctx.geom_utm, srid) if p_ctx is not None else None,
            )
        )
    if q_rows:
        session.add_all(q_rows)

    # 6. Topology Issues (Gaps, Component Corridors, Overlaps, Flagged/Small Sliver Profiles)
    t_rows: list[TopologyIssueRow] = []
    seen_topo_keys: set[tuple[str, str, str]] = set()

    for gp in topology.gaps:
        tk = ("GAP", gp.gap_category, gp.issue_hash)
        if tk in seen_topo_keys:
            continue
        seen_topo_keys.add(tk)
        t_rows.append(
            TopologyIssueRow(
                graph_run_id=run_row.run_id,
                village_id=dataset.village_id,
                issue_domain="GAP",
                issue_type=gp.gap_category,
                affected_parcel_ids_json=[ref.parcel_id for ref in gp.adjacent_parcels],
                affected_edge_ids_json=list(gp.bounding_edge_ids),
                affected_face_ids_json=[gp.face_id],
                area_sqm=_dec(gp.area_sqm, 4),
                perimeter_m=_dec(gp.perimeter_m, 4),
                compactness=_dec(gp.compactness, 6),
                minor_width_m=_dec(gp.minor_width_m, 4),
                major_len_m=_dec(gp.major_len_m, 4),
                severity=gp.severity,
                detection_method=gp.detection_method,
                algorithm_version=topology.algorithm_version,
                diagnostic_msg=gp.diagnostic_msg,
                recommended_action=gp.recommended_action,
                review_status="UNREVIEWED",
                issue_hash=gp.issue_hash,
                issue_geom_utm=_wkt(gp.geom_utm, srid),
            )
        )

    for cs in topology.component_separations:
        ih = hashlib.sha256(
            f"{dataset.village_code}:COMP:{cs.component_index}:{cs.parcel_ids}".encode("utf-8")
        ).hexdigest()
        tk = ("CORRIDOR_SEPARATION", cs.separation_category, ih)
        if tk in seen_topo_keys:
            continue
        seen_topo_keys.add(tk)
        t_rows.append(
            TopologyIssueRow(
                graph_run_id=run_row.run_id,
                village_id=dataset.village_id,
                issue_domain="CORRIDOR_SEPARATION",
                issue_type=cs.separation_category,
                affected_parcel_ids_json=list(cs.parcel_ids),
                affected_edge_ids_json=[],
                affected_face_ids_json=[],
                min_separation_m=_dec(cs.min_separation_m, 4),
                severity=cs.severity,
                detection_method="COMPONENT_STRTREE",
                algorithm_version=topology.algorithm_version,
                diagnostic_msg=cs.diagnostic_msg,
                recommended_action=cs.recommended_action,
                review_status="UNREVIEWED",
                issue_hash=ih,
                issue_geom_utm=None,
            )
        )

    for ov in topology.overlaps:
        pa_id = ov.parcel_a.parcel_id if ov.parcel_a.parcel_id in parcel_map else None
        pb_id = ov.parcel_b.parcel_id if ov.parcel_b.parcel_id in parcel_map else None
        ov_key_hash = hashlib.sha256(
            f"{ov.issue_hash}:{ov.parcel_a.parcel_id}:{ov.parcel_b.parcel_id}".encode("utf-8")
        ).hexdigest()
        tk = ("OVERLAP", ov.overlap_category, ov_key_hash)
        if tk in seen_topo_keys:
            continue
        seen_topo_keys.add(tk)
        t_rows.append(
            TopologyIssueRow(
                graph_run_id=run_row.run_id,
                village_id=dataset.village_id,
                issue_domain="OVERLAP",
                issue_type=ov.overlap_category,
                primary_parcel_id=pa_id,
                secondary_parcel_id=pb_id,
                primary_geom_version_id=ov.parcel_a.geom_version_id if pa_id else None,
                secondary_geom_version_id=ov.parcel_b.geom_version_id if pb_id else None,
                affected_parcel_ids_json=[ov.parcel_a.parcel_id, ov.parcel_b.parcel_id],
                affected_edge_ids_json=[],
                affected_face_ids_json=list(ov.planar_face_ids),
                area_sqm=_dec(ov.area_sqm, 4),
                perimeter_m=_dec(ov.perimeter_m, 4),
                severity=ov.severity,
                detection_method=ov.detection_method,
                algorithm_version=topology.algorithm_version,
                diagnostic_msg=ov.diagnostic_msg,
                recommended_action=ov.recommended_action,
                review_status="UNREVIEWED",
                issue_hash=ov_key_hash,
                issue_geom_utm=_wkt(ov.geom_utm, srid),
            )
        )

    for sp in sliver.parcel_profiles:
        if sp.sliver_class not in (
            "DEGENERATE_SHARD_CANDIDATE",
            "ELONGATED_STRIP_OR_SLIVER",
            "LEGITIMATE_SMALL_PARCEL",
        ):
            continue
        pid = sp.parcel_id if sp.parcel_id in parcel_map else None
        sh = hashlib.sha256(f"{dataset.village_code}:SLV:{sp.sliver_class}:{sp.parcel_id}".encode("utf-8")).hexdigest()
        tk = ("SLIVER", sp.sliver_class, sh)
        if tk in seen_topo_keys:
            continue
        seen_topo_keys.add(tk)
        p_ctx = parcel_map.get(pid) if pid is not None else None
        t_rows.append(
            TopologyIssueRow(
                graph_run_id=run_row.run_id,
                village_id=dataset.village_id,
                issue_domain="SLIVER",
                issue_type=sp.sliver_class,
                primary_parcel_id=pid,
                primary_geom_version_id=p_ctx.geom_version_id if p_ctx is not None else None,
                affected_parcel_ids_json=[sp.parcel_id],
                affected_edge_ids_json=[],
                affected_face_ids_json=[],
                area_sqm=_dec(sp.morphometrics.area_sqm, 4),
                perimeter_m=_dec(sp.morphometrics.perimeter_m, 4),
                compactness=_dec(sp.morphometrics.compactness, 6),
                minor_width_m=_dec(sp.morphometrics.minor_width_m, 4),
                major_len_m=_dec(sp.morphometrics.major_len_m, 4),
                severity=sp.severity,
                detection_method="MORPHOMETRICS_MRR",
                algorithm_version=sliver.algorithm_version,
                diagnostic_msg=sp.diagnostic_msg,
                recommended_action=sp.recommended_action,
                review_status="UNREVIEWED",
                issue_hash=sh,
                issue_geom_utm=_wkt(p_ctx.geom_utm, srid) if p_ctx is not None else None,
            )
        )

    if t_rows:
        session.add_all(t_rows)

    run_row.topology_issue_count = len(t_rows)
    run_row.status = "SUCCEEDED"
    job.status = "SUCCEEDED"

    session.add(
        AuditLog(
            action="PHASE4_PERSIST_VILLAGE_TOPOLOGY",
            entity_type="planar_graph_runs",
            entity_id=str(run_row.run_id),
            after_hash=run_hash,
            metadata_json={
                "village_code": dataset.village_code,
                "vertices": len(v_rows),
                "edges": len(e_rows),
                "face_links": len(face_rows),
                "adjacencies": len(adj_rows),
                "quality_issues": len(q_rows),
                "topology_issues": len(t_rows),
            },
        )
    )
    session.flush()

    return PersistedVillageRunSummary(
        run_id=run_row.run_id,
        village_id=dataset.village_id,
        village_code=dataset.village_code,
        run_hash=run_hash,
        reused_existing=False,
        vertices_written=len(v_rows),
        edges_written=len(e_rows),
        face_links_written=len(face_rows),
        adjacencies_written=len(adj_rows),
        quality_issues_written=len(q_rows),
        topology_issues_written=len(t_rows),
    )


def persist_taluka_seams(
    session: Session,
    report: TalukaSeamAnalysisReport,
    *,
    source_stage: str = "RAW_BHUNAKSHA",
) -> PersistedTalukaSeamSummary:
    """Atomically & idempotently persist Phase 4.7 cross-village seams and segments."""
    existing = session.execute(
        select(PlanarGraphRun).where(
            PlanarGraphRun.village_id.is_(None),
            PlanarGraphRun.run_scope == "TALUKA_SEAMS",
            PlanarGraphRun.source_stage == source_stage,
            PlanarGraphRun.algorithm_version == report.algorithm_version,
            PlanarGraphRun.run_hash == report.report_hash,
        )
    ).scalar_one_or_none()

    if existing is not None and existing.status == "SUCCEEDED":
        return PersistedTalukaSeamSummary(
            run_id=existing.run_id,
            run_hash=report.report_hash,
            reused_existing=True,
            seams_upserted=0,
            segments_written=0,
        )
    if existing is not None:
        session.execute(delete(PlanarGraphRun).where(PlanarGraphRun.run_id == existing.run_id))
        session.flush()

    job = ProcessingJob(
        scope_type="TALUKA",
        scope_id="BARAMATI_SEAMS",
        status="RUNNING",
    )
    session.add(job)
    session.flush()

    run_row = PlanarGraphRun(
        job_id=job.job_id,
        village_id=None,
        run_scope="TALUKA_SEAMS",
        source_stage=source_stage,
        metric_epsg=report.metric_epsg,
        snap_tolerance_m=Decimal("0.000000"),
        algorithm_version=report.algorithm_version,
        run_hash=report.report_hash,
        topology_issue_count=report.candidate_pair_count,
        status="RUNNING",
        metadata_json={
            "village_count": report.village_count,
            "candidate_pair_count": report.candidate_pair_count,
            "total_raw_overlap_ha": report.total_raw_overlap_ha,
            "v5_matched_pair_count": report.v5_matched_pair_count,
        },
    )
    session.add(run_row)
    session.flush()

    srid = int(report.metric_epsg or 32643)
    seams_upserted = 0
    seg_rows: list[VillageSeamSegmentRow] = []

    for seam in report.seams:
        if seam.village_a_id is None or seam.village_b_id is None:
            continue
        swapped = seam.village_a_id > seam.village_b_id
        va_id, vb_id = (seam.village_b_id, seam.village_a_id) if swapped else (seam.village_a_id, seam.village_b_id)

        shared_lines = [s.geom_utm for s in seam.segments if s.segment_type == "SHARED_EDGE" and isinstance(s.geom_utm, LineString)]
        shared_geom_wkt = _wkt(MultiLineString(shared_lines), srid) if shared_lines else None
        recon_status = (
            "CONFLICT_FLAGGED"
            if seam.geometric_consistency_status in ("OVERLAP_CONFLICT", "BORDER_GAP_DETECTED", "MISMATCHED_SEGMENTS")
            else "PENDING"
        )

        seam_row = session.execute(
            select(VillageSeam).where(VillageSeam.village_a_id == va_id, VillageSeam.village_b_id == vb_id)
        ).scalar_one_or_none()
        if seam_row is None:
            seam_row = VillageSeam(
                village_a_id=va_id,
                village_b_id=vb_id,
                shared_geom_utm=shared_geom_wkt,
                overlap_ha=_dec(seam.overlap_ha, 4),
                mismatch_m=_dec(seam.endpoint_mismatch_m, 3),
                shared_len_m=_dec(seam.shared_len_m, 4),
                min_separation_m=_dec(seam.min_separation_m, 4),
                geometric_consistency_status=seam.geometric_consistency_status,
                positional_accuracy_status=seam.positional_accuracy_status,
                has_ground_control_reference=seam.has_ground_control_reference,
                v5_comparison_diagnosis=seam.v5_comparison_diagnosis,
                seam_hash=seam.seam_hash,
                metadata_json={"flags": list(seam.diagnostic_flags), "graph_run_id": str(run_row.run_id)},
                has_duplicate_claim=(seam.overlap_ha > 0.0),
                reconciliation_status=recon_status,
            )
            session.add(seam_row)
            session.flush()
        else:
            seam_row.shared_geom_utm = shared_geom_wkt
            seam_row.overlap_ha = _dec(seam.overlap_ha, 4)
            seam_row.mismatch_m = _dec(seam.endpoint_mismatch_m, 3)
            seam_row.shared_len_m = _dec(seam.shared_len_m, 4)
            seam_row.min_separation_m = _dec(seam.min_separation_m, 4)
            seam_row.geometric_consistency_status = seam.geometric_consistency_status
            seam_row.positional_accuracy_status = seam.positional_accuracy_status
            seam_row.has_ground_control_reference = seam.has_ground_control_reference
            seam_row.v5_comparison_diagnosis = seam.v5_comparison_diagnosis
            seam_row.seam_hash = seam.seam_hash
            seam_row.metadata_json = {"flags": list(seam.diagnostic_flags), "graph_run_id": str(run_row.run_id)}
            seam_row.has_duplicate_claim = seam.overlap_ha > 0.0
            seam_row.reconciliation_status = recon_status
        seams_upserted += 1

        v5_dict = (
            {
                "v5_shared_len_m": seam.v5_reference.shared_len_m,
                "v5_overlap_ha": seam.v5_reference.overlap_ha,
                "v5_seam_mismatch_m": seam.v5_reference.seam_mismatch_m,
                "v5_seam_ok": seam.v5_reference.seam_ok,
                "diagnosis": seam.v5_comparison_diagnosis,
            }
            if seam.v5_reference is not None
            else {"diagnosis": seam.v5_comparison_diagnosis}
        )

        for seg in seam.segments:
            pa = seg.parcels_b if swapped else seg.parcels_a
            pb = seg.parcels_a if swapped else seg.parcels_b
            ea = list(seg.edge_ids_b) if swapped else list(seg.edge_ids_a)
            eb = list(seg.edge_ids_a) if swapped else list(seg.edge_ids_b)
            seg_rows.append(
                VillageSeamSegmentRow(
                    seam_id=seam_row.seam_id,
                    graph_run_id=run_row.run_id,
                    segment_index=seg.segment_id,
                    segment_type=seg.segment_type,
                    length_m=_dec(seg.length_m, 4) or Decimal("0"),
                    overlap_sqm=_dec(seg.overlap_sqm, 4) or Decimal("0"),
                    gap_width_m=_dec(seg.gap_width_m, 4),
                    edge_ids_a_json=ea,
                    edge_ids_b_json=eb,
                    parcels_a_json=[
                        {"parcel_id": p.parcel_id, "gat_no": p.gat_no, "geom_version_id": p.geom_version_id, "source_hash": p.source_hash}
                        for p in pa
                    ],
                    parcels_b_json=[
                        {"parcel_id": p.parcel_id, "gat_no": p.gat_no, "geom_version_id": p.geom_version_id, "source_hash": p.source_hash}
                        for p in pb
                    ],
                    v5_reference_json=v5_dict,
                    algorithm_version=report.algorithm_version,
                    diagnostic_msg=seg.diagnostic_msg,
                    review_status="UNREVIEWED",
                    geom_utm=_wkt(seg.geom_utm, srid),
                )
            )

    if seg_rows:
        session.add_all(seg_rows)

    run_row.status = "SUCCEEDED"
    job.status = "SUCCEEDED"
    session.add(
        AuditLog(
            action="PHASE4_PERSIST_TALUKA_SEAMS",
            entity_type="planar_graph_runs",
            entity_id=str(run_row.run_id),
            after_hash=report.report_hash,
            metadata_json={"seams": seams_upserted, "segments": len(seg_rows)},
        )
    )
    session.flush()

    return PersistedTalukaSeamSummary(
        run_id=run_row.run_id,
        run_hash=report.report_hash,
        reused_existing=False,
        seams_upserted=seams_upserted,
        segments_written=len(seg_rows),
    )
