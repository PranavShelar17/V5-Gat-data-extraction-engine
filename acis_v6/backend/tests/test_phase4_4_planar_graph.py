"""Phase 4.4 Synthetic & Real-Village Tests for Module 3 (Shared Planar Graph Engine)."""

from __future__ import annotations

import hashlib

import pytest
from shapely.geometry import Polygon, box

from app.database.session import session_scope
from app.gis.planar_graph import (
    PLANAR_GRAPH_ALGORITHM_VERSION,
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    build_planar_graph,
    build_village_planar_graph,
)
from app.gis.raw_geometry import load_village_raw_parcels


def test_snap_tolerance_nonzero_is_forbidden():
    with pytest.raises(ValueError, match="NO-MOVE"):
        PlanarGraphConfig(snap_precision_m=0.05)


def test_exact_2x2_grid_shared_arcs_and_order_invariance():
    p1 = box(450000.0, 2005000.0, 450100.0, 2005100.0)
    p2 = box(450100.0, 2005000.0, 450200.0, 2005100.0)
    p3 = box(450000.0, 2005100.0, 450100.0, 2005200.0)
    p4 = box(450100.0, 2005100.0, 450200.0, 2005200.0)

    # Shuffled vertex closure on p2 + reversed input list must produce identical canonical graph_hash
    p2_rot = Polygon([(450200.0, 2005000.0), (450200.0, 2005100.0), (450100.0, 2005100.0), (450100.0, 2005000.0), (450200.0, 2005000.0)])

    items_a = [
        PlanarGraphParcelInput(1, "1", p1, geom_version_id=101, source_hash="h1"),
        PlanarGraphParcelInput(2, "2", p2, geom_version_id=102, source_hash="h2"),
        PlanarGraphParcelInput(3, "3", p3, geom_version_id=103, source_hash="h3"),
        PlanarGraphParcelInput(4, "4", p4, geom_version_id=104, source_hash="h4"),
    ]
    items_b = [
        PlanarGraphParcelInput(4, "4", p4, geom_version_id=104, source_hash="h4"),
        PlanarGraphParcelInput(3, "3", p3, geom_version_id=103, source_hash="h3"),
        PlanarGraphParcelInput(2, "2", p2_rot, geom_version_id=102, source_hash="h2"),
        PlanarGraphParcelInput(1, "1", p1, geom_version_id=101, source_hash="h1"),
    ]

    ga = build_planar_graph(items_a, village_code="SYNTH_GRID", village_name_en="GridSynth")
    gb = build_planar_graph(items_b, village_code="SYNTH_GRID", village_name_en="GridSynth")

    assert ga.algorithm_version == PLANAR_GRAPH_ALGORITHM_VERSION
    assert ga.snap_precision_m == 0.0
    assert ga.max_input_vertex_shift_m == 0.0
    assert ga.graph_hash == gb.graph_hash
    assert ga.parcel_face_count == 4
    assert ga.overlap_face_count == 0
    assert ga.gap_face_count == 0
    assert ga.shared_edge_count == 4
    assert ga.perimeter_edge_count == 4
    assert ga.dangling_edge_count == 0
    assert ga.component_count == 1

    # Center junction (450100, 2005100) must have degree 4 and incident all 4 parcels
    center_vs = [v for v in ga.vertices if v.coord_key == (450100.0, 2005100.0)]
    assert len(center_vs) == 1
    assert center_vs[0].degree == 4
    assert center_vs[0].is_junction is True
    assert center_vs[0].incident_parcel_ids == (1, 2, 3, 4)


def test_many_to_many_overlaps_sub_cm_sliver_enclosed_gap_and_tiny_parcel():
    # Outer ring boxes forming an enclosed 20x20 gap at [450040..450060, 2005040..2005060]
    west = box(450000.0, 2005000.0, 450040.0, 2005100.0)
    south = box(450040.0, 2005000.0, 450100.0, 2005040.0)
    north = box(450040.0, 2005060.0, 450100.0, 2005100.0)
    # East overlaps south & north by a sub-centimeter 0.005 m strip! (5 mm overlap sliver)
    east = box(450060.0, 2005039.995, 450100.0, 2005060.005)
    # Tiny 0.025 sqm parcel touching corner (must NEVER be deleted or simplified)
    tiny = box(450100.0, 2005000.0, 450100.1, 2005000.25)

    g = build_planar_graph(
        [
            PlanarGraphParcelInput(10, "10", west, geom_version_id=1001, source_hash="hw"),
            PlanarGraphParcelInput(11, "11", south, geom_version_id=1002, source_hash="hs"),
            PlanarGraphParcelInput(12, "12", north, geom_version_id=1003, source_hash="hn"),
            PlanarGraphParcelInput(13, "13", east, geom_version_id=1004, source_hash="he"),
            PlanarGraphParcelInput(14, "801", tiny, geom_version_id=1005, source_hash="ht"),
        ],
        village_code="SYNTH_M2M",
        village_name_en="ManyToMany",
    )

    assert g.max_input_vertex_shift_m == 0.0
    assert g.gap_face_count == 1
    assert g.overlap_face_count == 2  # Two 5 mm overlap faces: (11,13) and (12,13)
    assert g.parcel_face_count == 5

    # Verify enclosed gap preserved cleanly with 0 covering parcels and gap boundaries labeled
    gaps = [f for f in g.faces if f.role == "ENCLOSED_GAP_FACE"]
    assert len(gaps) == 1
    assert pytest.approx(gaps[0].area_sqm, rel=1e-6) == 400.0
    assert gaps[0].covering_parcel_ids == ()
    gap_edges = [e for e in g.edges if e.boundary_type == "ENCLOSED_GAP_BOUNDARY"]
    assert len(gap_edges) >= 1

    # Verify tiny 0.025 sqm polygon preserved intact
    tiny_faces = [f for f in g.faces if f.covering_parcel_ids == (14,)]
    assert len(tiny_faces) == 1
    assert pytest.approx(tiny_faces[0].area_sqm, rel=1e-6) == 0.025

    # Verify many-to-many relationships on overlap faces
    overlap_faces = [f for f in g.faces if f.role == "OVERLAP_FACE"]
    cov_pairs = {f.covering_parcel_ids for f in overlap_faces}
    assert cov_pairs == {(11, 13), (12, 13)}
    assert set(g.parcel_to_face_ids(13)).issuperset({f.face_id for f in overlap_faces})
    assert all(
        edge.boundary_type == "OVERLAP_BOUNDARY"
        for f in overlap_faces
        for eid in f.boundary_edge_ids
        for edge in (g.edges[eid],)
    )


def test_unnoded_crossing_disconnected_island_and_near_miss_never_snapped():
    # Diagonal diamond crossing box without shared vertices -> creates X-crossing nodes during noding
    square = box(450000.0, 2005000.0, 450100.0, 2005100.0)
    tilted = Polygon([(450050.0, 2004980.0), (450120.0, 2005050.0), (450050.0, 2005120.0), (449980.0, 2005050.0), (450050.0, 2004980.0)])
    # Disconnected island positioned with a 0.25 m near-miss corner gap (must NEVER snap!)
    island = box(450120.25, 2005000.0, 450170.25, 2005050.0)

    orig_island_hash = hashlib.sha256(island.wkb).hexdigest()
    g = build_planar_graph(
        [
            PlanarGraphParcelInput(1, "1", square, geom_version_id=1, source_hash="a"),
            PlanarGraphParcelInput(2, "2", tilted, geom_version_id=2, source_hash="b"),
            PlanarGraphParcelInput(3, "3", island, geom_version_id=3, source_hash="c"),
        ],
        config=PlanarGraphConfig(near_miss_probe_m=0.50),
    )

    assert g.max_input_vertex_shift_m == 0.0
    assert hashlib.sha256(island.wkb).hexdigest() == orig_island_hash
    assert g.crossing_nodes_count >= 4
    assert g.component_count == 2
    assert g.overlap_face_count == 1
    assert g.near_miss_vertex_pairs >= 1
    assert any(pytest.approx(nm.distance_m, abs=1e-5) == 0.25 for nm in g.near_misses)


def test_real_baramati_villages_planar_graph_read_only():
    with session_scope() as session:
        pingle = load_village_raw_parcels(session, village_name_en="Pinglewasti")
        mmkh = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
        ambi = load_village_raw_parcels(session, village_name_en="Ambi_Khurd")
        chand = load_village_raw_parcels(session, village_name_en="Chandgudewadi")
        naroli = load_village_raw_parcels(session, village_name_en="Naroli")

    for ds in (pingle, mmkh, ambi, chand, naroli):
        graph = build_village_planar_graph(ds)
        assert graph.snap_precision_m == 0.0
        assert graph.max_input_vertex_shift_m == 0.0
        assert graph.included_parcel_count == len(ds.parcels)
        assert graph.excluded_parcel_count == 0
        assert graph.shared_edge_count > 0
        assert graph.parcel_face_count >= len(ds.parcels) - 5  # Overlaps/splits bounded tightly
        assert len({link.parcel_id for link in graph.face_parcel_links}) == len(ds.parcels)

    # Confirm Ambi_Khurd Gat 801 (0.0260 sqm tiny parcel) survived strictly intact
    g_ambi = build_village_planar_graph(ambi)
    gat801_links = [lnk for lnk in g_ambi.face_parcel_links if lnk.gat_no == "801"]
    assert len(gat801_links) == 1
    assert gat801_links[0].face_area_sqm < 0.05

    # Confirm deterministic hash stability regardless of village parcel ordering
    g_mmkh_1 = build_village_planar_graph(mmkh)
    g_mmkh_rev = build_planar_graph(
        list(reversed(mmkh.parcels)),
        village_id=mmkh.village_id,
        village_code=mmkh.village_code,
        village_name_en=mmkh.village_name_en,
        metric_epsg=mmkh.resolved_metric_epsg,
    )
    assert g_mmkh_1.graph_hash == g_mmkh_rev.graph_hash
