"""Phase 4.5 Synthetic & Real-Village Tests for Module 4 (Parcel Adjacency Engine)."""

from __future__ import annotations

import pytest
from shapely.geometry import box

from app.database.session import session_scope
from app.gis.adjacency import (
    ADJACENCY_ALGORITHM_VERSION,
    AdjacencyConfig,
    build_village_adjacency,
    get_isolated_parcels,
    get_parcel_neighbors,
    get_unexpected_neighbor_anomalies,
    get_village_border_parcels,
)
from app.gis.planar_graph import (
    PlanarGraphConfig,
    PlanarGraphParcelInput,
    build_planar_graph,
    build_village_planar_graph,
)
from app.gis.raw_geometry import load_village_raw_parcels


def test_adjacency_distinguishes_shared_edge_vertex_touch_overlap_and_near_miss():
    # P1 & P2 share a clean 100 m north-south boundary along x = 450100
    p1 = box(450000.0, 2005000.0, 450100.0, 2005100.0)
    p2 = box(450100.0, 2005000.0, 450200.0, 2005100.0)
    # P3 touches P2 strictly at corner (450200, 2005100) only (no shared edge!)
    p3 = box(450200.0, 2005100.0, 450300.0, 2005200.0)
    # P4 overlaps P2 across [450150..450200, 2005000..2005040] = 2000 sqm, and extends outside
    p4 = box(450150.0, 2004960.0, 450250.0, 2005040.0)
    # P5 sits strictly 0.25 m south of P1 -> near-miss within 0.50 m probe, NEVER adjacent!
    p5 = box(450000.0, 2004949.75, 450050.0, 2004999.75)

    g = build_planar_graph(
        [
            PlanarGraphParcelInput(1, "1", p1, geom_version_id=101, source_hash="sh1"),
            PlanarGraphParcelInput(2, "2", p2, geom_version_id=102, source_hash="sh2"),
            PlanarGraphParcelInput(3, "3", p3, geom_version_id=103, source_hash="sh3"),
            PlanarGraphParcelInput(4, "4", p4, geom_version_id=104, source_hash="sh4"),
            PlanarGraphParcelInput(5, "5", p5, geom_version_id=105, source_hash="sh5"),
        ],
        village_code="SYNTH_ADJ",
        village_name_en="AdjSynth",
        config=PlanarGraphConfig(near_miss_probe_m=0.50),
    )
    rep = build_village_adjacency(g)

    assert rep.algorithm_version == ADJACENCY_ALGORITHM_VERSION
    assert rep.parcel_count == 5

    # P1 edge neighbors must be strictly P2 (length == 100.0 m); NEVER P5 despite 0.25 m gap
    nbs_p1_default = get_parcel_neighbors(rep, 1)
    assert [n.parcel_id for n in nbs_p1_default] == [2]
    assert nbs_p1_default[0].relationship_type == "SHARED_EDGE"
    assert pytest.approx(nbs_p1_default[0].shared_boundary_len_m, rel=1e-6) == 100.0
    assert nbs_p1_default[0].geom_version_id == 102
    assert nbs_p1_default[0].source_hash == "sh2"
    assert len(nbs_p1_default[0].shared_edge_ids) == 1

    # Corner-only touch (P2 <-> P3): excluded by default, returned when include_vertex_touch=True
    assert all(n.parcel_id != 3 for n in get_parcel_neighbors(rep, 2, include_vertex_touch=False))
    nbs_p2_with_touch = get_parcel_neighbors(rep, 2, include_vertex_touch=True)
    p3_view = [n for n in nbs_p2_with_touch if n.parcel_id == 3]
    assert len(p3_view) == 1
    assert p3_view[0].relationship_type == "VERTEX_TOUCH"
    assert p3_view[0].shared_edge_count == 0
    assert p3_view[0].shared_boundary_len_m == 0.0
    assert len(p3_view[0].touch_vertex_ids) == 1

    # Overlap pair (P2 <-> P4): 2000 sqm overlap area; excluded if include_overlaps=False unless also sharing exterior edge
    p4_view = [n for n in get_parcel_neighbors(rep, 2, include_overlaps=True) if n.parcel_id == 4]
    assert len(p4_view) == 1
    assert p4_view[0].relationship_type == "OVERLAP"
    assert pytest.approx(p4_view[0].overlap_area_sqm, rel=1e-6) == 2000.0
    assert p4_view[0].shared_edge_count == 0
    assert all(n.parcel_id != 4 for n in get_parcel_neighbors(rep, 2, include_overlaps=False))

    # Near-miss P1 <-> P5: strictly isolated from edges & neighbor lists, captured cleanly in near_miss_pairs
    assert get_parcel_neighbors(rep, 5, include_vertex_touch=True, include_overlaps=True) == ()
    assert [iso.parcel_id for iso in get_isolated_parcels(rep)] == [5]
    assert any(
        nm.parcel_id_a == 1
        and nm.parcel_id_b == 5
        and nm.is_adjacent is False
        and nm.classification == "NEAR_MISS_NOT_ADJACENT"
        and pytest.approx(nm.min_vertex_distance_m, abs=1e-5) == 0.25
        for nm in rep.near_miss_pairs
    )


def test_village_border_gap_exposure_and_high_neighbor_hub():
    # Long road/corridor strip hub sharing edges with 14 adjacent strips + an enclosed gap on top
    parcels = [PlanarGraphParcelInput(100, "100", box(450000.0, 2005000.0, 450140.0, 2005010.0), geom_version_id=100, source_hash="hub")]
    for i in range(14):
        parcels.append(
            PlanarGraphParcelInput(
                i + 1,
                str(i + 1),
                box(450000.0 + i * 10.0, 2005010.0, 450000.0 + (i + 1) * 10.0, 2005050.0),
                geom_version_id=i + 1,
                source_hash=f"s{i+1}",
            )
        )
    # Cap parcels enclosing a gap over parcels 2..13 between y=2005050..2005070
    parcels.append(PlanarGraphParcelInput(200, "200", box(450000.0, 2005050.0, 450010.0, 2005090.0), geom_version_id=200, source_hash="w"))
    parcels.append(PlanarGraphParcelInput(201, "201", box(450130.0, 2005050.0, 450140.0, 2005090.0), geom_version_id=201, source_hash="e"))
    parcels.append(PlanarGraphParcelInput(202, "202", box(450010.0, 2005070.0, 450130.0, 2005090.0), geom_version_id=202, source_hash="n"))

    g = build_planar_graph(parcels, village_code="SYNTH_HUB", village_name_en="HubSynth")
    rep = build_village_adjacency(g, config=AdjacencyConfig(high_neighbor_threshold=12))

    # Hub parcel 100 contacts 14 neighbors (> 12) -> HIGH_NEIGHBOR_HUB anomaly
    anoms = get_unexpected_neighbor_anomalies(rep)
    assert any(a.parcel_id == 100 and a.anomaly_category == "HIGH_NEIGHBOR_HUB" and a.neighbor_count == 14 for a in anoms)

    # Interior gap bounded along top of strip 2..13
    border_ids = {b.parcel_id for b in get_village_border_parcels(rep)}
    assert {100, 200, 201, 202}.issubset(border_ids)
    # Strip 5 sits between strip 4, 6, hub 100, and the enclosed gap (does NOT touch outside hull)
    assert 5 not in border_ids
    prof_5 = [p for p in rep.parcel_profiles if p.parcel_id == 5][0]
    assert pytest.approx(prof_5.enclosed_gap_exposure_m, rel=1e-6) == 10.0


def test_real_baramati_villages_adjacency_read_only():
    with session_scope() as session:
        pingle = load_village_raw_parcels(session, village_name_en="Pinglewasti")
        mmkh = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
        ambi = load_village_raw_parcels(session, village_name_en="Ambi_Khurd")
        karhati = load_village_raw_parcels(session, village_name_en="Karhati")

    for ds in (pingle, mmkh, ambi, karhati):
        g = build_village_planar_graph(ds)
        rep = build_village_adjacency(g)
        assert rep.parcel_count == len(ds.parcels)
        assert rep.shared_edge_pair_count > 0
        assert rep.border_parcel_count > 0
        assert rep.total_shared_boundary_len_m > 0.0
        assert all(not nm.is_adjacent and nm.classification == "NEAR_MISS_NOT_ADJACENT" for nm in rep.near_miss_pairs)

    # Deterministic adjacency hash check against reverse-ordered input
    g_mmkh = build_village_planar_graph(mmkh)
    g_mmkh_rev = build_planar_graph(
        list(reversed(mmkh.parcels)),
        village_id=mmkh.village_id,
        village_code=mmkh.village_code,
        village_name_en=mmkh.village_name_en,
        metric_epsg=mmkh.resolved_metric_epsg,
    )
    assert build_village_adjacency(g_mmkh).adjacency_hash == build_village_adjacency(g_mmkh_rev).adjacency_hash
    rep_mmkh = build_village_adjacency(g_mmkh)
    assert (rep_mmkh.overlap_pair_count + rep_mmkh.shared_edge_and_overlap_pair_count) >= 1
