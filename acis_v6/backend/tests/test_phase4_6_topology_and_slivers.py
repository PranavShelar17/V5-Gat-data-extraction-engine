"""Phase 4.6 Synthetic & Real-Village Tests for Modules 5 & 6 (Gap, Overlap & Sliver Detection)."""

from __future__ import annotations

import hashlib

import pytest
from shapely.geometry import box

from app.database.session import session_scope
from app.gis.adjacency import build_village_adjacency
from app.gis.planar_graph import PlanarGraphParcelInput, build_planar_graph, build_village_planar_graph
from app.gis.raw_geometry import load_village_raw_parcels
from app.gis.sliver_detector import (
    SLIVER_DETECTOR_ALGORITHM_VERSION,
    SliverParcelInput,
    detect_slivers,
    detect_village_slivers,
)
from app.gis.topology_issues import (
    TOPOLOGY_ISSUES_ALGORITHM_VERSION,
    TopologyDetectionConfig,
    detect_topology_issues,
    detect_village_topology_issues,
)


def test_gap_overlap_and_corridor_classifications_non_destructive():
    # Build enclosed 40x40 large gap at [450020..450060, 2005020..2005060] = 1600 sqm
    p_w = box(450000.0, 2005000.0, 450020.0, 2005080.0)
    p_s = box(450020.0, 2005000.0, 450080.0, 2005020.0)
    p_n = box(450020.0, 2005060.0, 450080.0, 2005080.0)
    p_e = box(450060.0, 2005020.0, 450080.0, 2005060.0)

    # Surround an elongated linear corridor gap [450100..450200, 2005010..2005020] = 100x10 = 1000 sqm bordering >= 4 parcels
    c_w = box(450090.0, 2005000.0, 450100.0, 2005030.0)
    c_e = box(450200.0, 2005000.0, 450210.0, 2005030.0)
    c_s1 = box(450100.0, 2005000.0, 450150.0, 2005010.0)
    c_s2 = box(450150.0, 2005000.0, 450200.0, 2005010.0)
    c_n1 = box(450100.0, 2005020.0, 450150.0, 2005030.0)
    c_n2 = box(450150.0, 2005020.0, 450200.0, 2005030.0)

    # Partial overlap: [449990..450010, 2005000..2005020] = 400 sqm overlapping p_w by 200 sqm (50% -> PARCEL_OVERLAP)
    ov_partial = box(449990.0, 2005000.0, 450010.0, 2005020.0)
    # Duplicate coverage: 360 / 360 = 100% (>= 85% -> DUPLICATE_COVERAGE)
    ov_dup_base = box(450300.0, 2005000.0, 450320.0, 2005020.0)
    ov_dup_copy = box(450300.0, 2005000.0, 450318.0, 2005020.0)
    # 0.01 x 2.0 = 0.02 sqm micro-overlap (< 0.05 -> MICRO_OVERLAP_NOISE)
    ov_micro_a = box(450400.0, 2005000.0, 450420.0, 2005020.0)
    ov_micro_b = box(450419.99, 2005018.0, 450439.99, 2005020.0)

    # Enclosed GAP_SLIVER (0.5 m x 20 m = 10 sqm crack between two surrounding caps)
    gs_w = box(450500.0, 2005000.0, 450510.0, 2005040.0)
    gs_e = box(450510.5, 2005000.0, 450520.5, 2005040.0)
    gs_s = box(450510.0, 2005000.0, 450510.5, 2005010.0)
    gs_n = box(450510.0, 2005030.0, 450510.5, 2005040.0)

    # Disconnected components: corridor block sits 12 m east of c_e (>= 3 m), narrow block sits 0.8 m north (< 3 m)
    comp_corridor = box(450222.0, 2005000.0, 450242.0, 2005020.0)
    comp_narrow = box(450000.0, 2005080.8, 450020.0, 2005100.8)

    items = [
        PlanarGraphParcelInput(1, "1", p_w, geom_version_id=101, source_hash="h1"),
        PlanarGraphParcelInput(2, "2", p_s, geom_version_id=102, source_hash="h2"),
        PlanarGraphParcelInput(3, "3", p_n, geom_version_id=103, source_hash="h3"),
        PlanarGraphParcelInput(4, "4", p_e, geom_version_id=104, source_hash="h4"),
        PlanarGraphParcelInput(5, "5", c_w, geom_version_id=105, source_hash="h5"),
        PlanarGraphParcelInput(6, "6", c_e, geom_version_id=106, source_hash="h6"),
        PlanarGraphParcelInput(7, "7", c_s1, geom_version_id=107, source_hash="h7"),
        PlanarGraphParcelInput(8, "8", c_s2, geom_version_id=108, source_hash="h8"),
        PlanarGraphParcelInput(9, "9", c_n1, geom_version_id=109, source_hash="h9"),
        PlanarGraphParcelInput(10, "10", c_n2, geom_version_id=110, source_hash="h10"),
        PlanarGraphParcelInput(11, "11", ov_partial, geom_version_id=111, source_hash="h11"),
        PlanarGraphParcelInput(12, "12", ov_dup_base, geom_version_id=112, source_hash="h12"),
        PlanarGraphParcelInput(13, "13", ov_dup_copy, geom_version_id=113, source_hash="h13"),
        PlanarGraphParcelInput(14, "14", ov_micro_a, geom_version_id=114, source_hash="h14"),
        PlanarGraphParcelInput(15, "15", ov_micro_b, geom_version_id=115, source_hash="h15"),
        PlanarGraphParcelInput(16, "16", comp_corridor, geom_version_id=116, source_hash="h16"),
        PlanarGraphParcelInput(17, "17", comp_narrow, geom_version_id=117, source_hash="h17"),
        PlanarGraphParcelInput(18, "18", gs_w, geom_version_id=118, source_hash="h18"),
        PlanarGraphParcelInput(19, "19", gs_e, geom_version_id=119, source_hash="h19"),
        PlanarGraphParcelInput(20, "20", gs_s, geom_version_id=120, source_hash="h20"),
        PlanarGraphParcelInput(21, "21", gs_n, geom_version_id=121, source_hash="h21"),
    ]
    hashes_before = {i.parcel_id: hashlib.sha256(i.geom_utm.wkb).hexdigest() for i in items}

    g = build_planar_graph(items, village_code="SYNTH_TOPO", village_name_en="TopoSynth")
    adj = build_village_adjacency(g)
    rep = detect_topology_issues(items, g, adj, config=TopologyDetectionConfig())

    assert rep.algorithm_version == TOPOLOGY_ISSUES_ALGORITHM_VERSION
    assert rep.large_uncovered_gap_count == 1
    assert rep.corridor_separation_gap_count == 1
    assert rep.gap_sliver_count == 1
    assert rep.duplicate_coverage_count == 1
    assert rep.parcel_overlap_count == 1
    assert rep.micro_overlap_count == 1
    assert rep.planar_vs_strtree_area_diff_sqm < 1e-6
    assert rep.legitimate_corridor_component_count >= 1
    assert rep.narrow_component_gap_count >= 1

    # Confirm zero clipping or input geometry mutation
    for i in items:
        assert hashlib.sha256(i.geom_utm.wkb).hexdigest() == hashes_before[i.parcel_id]

    # Confirm corridor gap keeps all 6 surrounding parcel references intact
    corr_gap = [gp for gp in rep.gaps if gp.gap_category == "CORRIDOR_SEPARATION_GAP"][0]
    assert {ref.parcel_id for ref in corr_gap.adjacent_parcels} == {5, 6, 7, 8, 9, 10}


def test_sliver_detector_separates_shards_slivers_corridors_and_legitimate_small_parcels():
    shard = box(450000.0, 2005000.0, 450010.0, 2005000.05)  # 0.5 sqm razor sliver
    thin_strip = box(450020.0, 2005000.0, 450120.0, 2005001.0)  # 100 sqm, 1 m wide (< 3 m)
    canal_corridor = box(450000.0, 2005020.0, 450300.0, 2005030.0)  # 3000 sqm, 10 m wide, aspect 30
    well_plot = box(450000.0, 2005050.0, 450005.0, 2005055.0)  # 25 sqm compact square (C = 0.785)
    standard = box(450050.0, 2005050.0, 450150.0, 2005150.0)  # 10,000 sqm standard parcel

    parcels = [
        SliverParcelInput(1, "1", shard, geom_version_id=1, source_hash="s1", recorded_area_ha=0.5),
        SliverParcelInput(2, "2", thin_strip, geom_version_id=2, source_hash="s2", recorded_area_ha=0.01),
        SliverParcelInput(3, "3", canal_corridor, geom_version_id=3, source_hash="s3", recorded_area_ha=0.30),
        SliverParcelInput(4, "4", well_plot, geom_version_id=4, source_hash="s4", recorded_area_ha=0.0025),
        SliverParcelInput(5, "5", standard, geom_version_id=5, source_hash="s5", recorded_area_ha=1.0),
    ]
    rep = detect_slivers(parcels, village_code="SYNTH_SLV", village_name_en="SliverSynth")
    by_pid = {p.parcel_id: p for p in rep.parcel_profiles}

    assert rep.algorithm_version == SLIVER_DETECTOR_ALGORITHM_VERSION
    assert rep.total_parcels_checked == 5
    assert by_pid[1].sliver_class == "DEGENERATE_SHARD_CANDIDATE"
    assert by_pid[1].is_flagged_for_review is True
    assert by_pid[2].sliver_class == "ELONGATED_STRIP_OR_SLIVER"
    assert by_pid[2].is_flagged_for_review is True
    assert by_pid[3].sliver_class == "ELONGATED_CORRIDOR_PARCEL"
    assert by_pid[3].is_flagged_for_review is False
    assert by_pid[4].sliver_class == "LEGITIMATE_SMALL_PARCEL"
    assert by_pid[4].is_flagged_for_review is False
    assert by_pid[5].sliver_class == "STANDARD_PARCEL"
    assert by_pid[5].is_flagged_for_review is False


def test_real_baramati_topology_and_sliver_benchmarks_read_only():
    with session_scope() as session:
        mmkh = load_village_raw_parcels(session, village_name_en="Malegaon_Khurd")
        ambi = load_village_raw_parcels(session, village_name_en="Ambi_Khurd")
        chand = load_village_raw_parcels(session, village_name_en="Chandgudewadi")
        dorle = load_village_raw_parcels(session, village_name_en="Dorlewadi")
        karhati = load_village_raw_parcels(session, village_name_en="Karhati")

    for ds in (mmkh, ambi, chand, dorle, karhati):
        g = build_village_planar_graph(ds)
        adj = build_village_adjacency(g)
        topo = detect_village_topology_issues(ds, g, adj)
        sliv = detect_village_slivers(ds, adjacency=adj, topology_report=topo)

        assert topo.planar_vs_strtree_area_diff_sqm < 1e-2
        assert sliv.total_parcels_checked == len(ds.parcels)
        assert sliv.total_gaps_assessed == topo.gap_count

    # Malegaon_Khurd raw overlap (~1,891.41 sqm) & enclosed gap (~102,877.86 sqm) cross-validated
    g_mmkh = build_village_planar_graph(mmkh)
    t_mmkh = detect_village_topology_issues(mmkh, g_mmkh)
    assert t_mmkh.overlap_count == 1
    assert pytest.approx(t_mmkh.total_pairwise_overlap_area_sqm, abs=0.5) == 1891.41
    assert t_mmkh.gap_count == 1
    assert pytest.approx(t_mmkh.total_gap_area_sqm, abs=1.0) == 102877.86

    # Ambi_Khurd Gat 801 & Chandgudewadi Gat 369/370 caught cleanly without deletion
    s_ambi = detect_village_slivers(ambi)
    gat801 = [p for p in s_ambi.parcel_profiles if p.gat_no == "801"][0]
    assert gat801.sliver_class == "DEGENERATE_SHARD_CANDIDATE"

    s_chand = detect_village_slivers(chand)
    by_gat_c = {p.gat_no: p for p in s_chand.parcel_profiles}
    assert by_gat_c["369"].sliver_class == "DEGENERATE_SHARD_CANDIDATE"
    assert by_gat_c["370"].sliver_class == "DEGENERATE_SHARD_CANDIDATE"

    # Dorlewadi raw overlaps (> 12 Ha) & Karhati clean zero-overlap confirmation
    g_dorle = build_village_planar_graph(dorle)
    t_dorle = detect_village_topology_issues(dorle, g_dorle)
    assert t_dorle.overlap_count >= 10
    assert t_dorle.total_pairwise_overlap_area_sqm > 120000.0

    g_karh = build_village_planar_graph(karhati)
    t_karh = detect_village_topology_issues(karhati, g_karh)
    assert t_karh.overlap_count == 0
    assert t_karh.gap_count == 32
