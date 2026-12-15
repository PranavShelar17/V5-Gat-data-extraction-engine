"""Phase 4.1 Environment Compatibility & NO-MOVE Synthetic Planar Graph Verification Tests."""

from __future__ import annotations

from pathlib import Path
import sqlite3

import numpy as np
from pyogrio import raw as pyogrio_raw
from pyproj import Transformer
import shapely
from shapely import to_wkb, wkb as shapely_wkb
from shapely.geometry import Polygon, box
from sqlalchemy import text

from app.database.session import get_engine
from app.gis.no_move_graph import InputParcelGeom, build_no_move_planar_graph
from app.gis.precision import NO_MOVE_SNAP_TOLERANCE_M, resolve_utm_epsg


def test_dynamic_utm_resolution_maharashtra():
    assert NO_MOVE_SNAP_TOLERANCE_M == 0.0
    # Baramati / Pune (Zone 43N)
    assert resolve_utm_epsg(74.513, 18.133) == 32643
    # Nagpur / Eastern Maharashtra (>78E, Zone 44N)
    assert resolve_utm_epsg(79.088, 21.146) == 32644


def test_shapely_pyproj_pyogrio_postgis_compatibility(tmp_path: Path):
    # 1. Verify read-only PostGIS <-> Shapely WKB round-trip on a real Stage C parcel
    eng = get_engine()
    with eng.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT ST_AsBinary(geom_wgs84) AS wkb4326, ST_AsBinary(geom_utm) AS wkb32643, area_sqm
                FROM parcel_geometry_versions
                WHERE stage = 'RAW_BHUNAKSHA'
                ORDER BY geom_version_id
                LIMIT 1
                """
            )
        ).mappings().one()

    g4326 = shapely_wkb.loads(bytes(row["wkb4326"]))
    g32643 = shapely_wkb.loads(bytes(row["wkb32643"]))
    assert g4326.is_valid and g32643.is_valid
    assert abs(float(g32643.area) - float(row["area_sqm"])) < 0.05

    # Verify PyProj forward projection matches stored PostGIS UTM geometry sub-millimeter
    tr = Transformer.from_crs(4326, 32643, always_xy=True)
    reproj_utm = shapely.transform(g4326, tr.transform, interleaved=False)
    assert abs(float(reproj_utm.area) - float(g32643.area)) < 1e-3

    # 2. Verify Pyogrio writes valid GeoPackage with native GDAL R-tree spatial index
    gpkg_out = tmp_path / "phase4_compat.gpkg"
    pyogrio_raw.write(
        str(gpkg_out),
        geometry=np.array([to_wkb(g32643)], dtype=object),
        field_data=[np.array(["101"], dtype=object)],
        fields=["gat_no"],
        geometry_type="MultiPolygon",
        crs="EPSG:32643",
        driver="GPKG",
    )
    conn_gpkg = sqlite3.connect(f"file:{gpkg_out.resolve()}?mode=ro", uri=True)
    try:
        rtree_tables = [
            r[0]
            for r in conn_gpkg.execute("SELECT name FROM sqlite_master WHERE name LIKE 'rtree_%'").fetchall()
        ]
    finally:
        conn_gpkg.close()
    assert len(rtree_tables) >= 1


def test_clean_2x2_grid_exact_no_move_topology():
    # 4 exact 100x100m squares sharing inner walls
    parcels = [
        InputParcelGeom(1, "1", box(450000, 2005000, 450100, 2005100)),
        InputParcelGeom(2, "2", box(450100, 2005000, 450200, 2005100)),
        InputParcelGeom(3, "3", box(450000, 2005100, 450100, 2005200)),
        InputParcelGeom(4, "4", box(450100, 2005100, 450200, 2005200)),
    ]
    res = build_no_move_planar_graph(parcels)
    assert res.shape_vertex_count == 9
    assert sum(1 for v in res.vertices if v.is_junction) == 5  # 4 perimeter junctions + 1 center cross
    assert sum(1 for e in res.edges if e.is_shared) == 4  # 4 internal shared walls
    assert len(res.faces) == 4
    assert all(f.role == "PARCEL_FACE" for f in res.faces)
    assert res.dangling_edge_count == 0
    assert res.component_count == 1
    assert res.crossing_nodes_count == 0
    assert res.max_input_vertex_shift_m == 0.0


def test_enclosed_gap_sliver_detected_never_deleted():
    # 4 perimeter strips enclosing an unmapped 2m x 100m interior gap
    parcels = [
        InputParcelGeom(10, "10", box(450000, 2005000, 450050, 2005150)),  # West
        InputParcelGeom(11, "11", box(450052, 2005000, 450100, 2005150)),  # East (2m gap x=50..52)
        InputParcelGeom(12, "12", box(450050, 2005000, 450052, 2005025)),  # South plug
        InputParcelGeom(13, "13", box(450050, 2005125, 450052, 2005150)),  # North plug
    ]
    res = build_no_move_planar_graph(parcels)
    gap_faces = [f for f in res.faces if f.role == "ENCLOSED_GAP_FACE"]
    parcel_faces = [f for f in res.faces if f.role == "PARCEL_FACE"]
    assert len(parcel_faces) == 4
    assert len(gap_faces) == 1
    assert abs(gap_faces[0].area_sqm - 200.0) < 1e-6  # 2m x 100m interior gap
    assert res.max_input_vertex_shift_m == 0.0


def test_overlap_and_duplicate_detected_without_clipping():
    parcels = [
        InputParcelGeom(21, "21", box(450000, 2005000, 450100, 2005100)),
        InputParcelGeom(22, "22", box(450090, 2005000, 450190, 2005100)),  # 10x100 = 1000 sqm overlap
        InputParcelGeom(23, "23", box(450000, 2005000, 450100, 2005100)),  # Exact duplicate of 21
    ]
    res = build_no_move_planar_graph(parcels)
    ovl_faces = [f for f in res.faces if f.role == "OVERLAP_FACE"]
    assert len(ovl_faces) >= 2
    covered_sets = {f.covering_parcel_ids for f in ovl_faces}
    assert (21, 22, 23) in covered_sets
    assert (21, 23) in covered_sets
    # Input parcels must remain unclipped & unaltered
    assert res.max_input_vertex_shift_m == 0.0


def test_unnoded_crossing_island_and_tiny_polygon_preserved():
    # Crossing rectangles creating un-noded crossing points + tiny 5m2 valid ribbon + disconnected island
    parcels = [
        InputParcelGeom(31, "31", box(450000, 2005000, 450100, 2005040)),
        InputParcelGeom(32, "32", box(450040, 2004980, 450060, 2005060)),  # Crosses 31 cleanly
        InputParcelGeom(33, "33", box(450000, 2005040, 450010, 2005040.5)),  # Tiny 5 sqm parcel MUST NOT be deleted
        InputParcelGeom(34, "34", box(450500, 2005500, 450550, 2005550)),  # Disconnected island parcel
    ]
    res = build_no_move_planar_graph(parcels)
    assert res.crossing_nodes_count >= 4  # Crossing nodes introduced by exact noding
    assert res.component_count == 2  # Main connected cluster + island 34
    assert any(f.covering_parcel_ids == (33,) and abs(f.area_sqm - 5.0) < 1e-6 for f in res.faces)
    assert res.max_input_vertex_shift_m == 0.0


def test_near_miss_gap_flagged_never_snapped_and_deterministic():
    # 0.20 m un-noded gap between adjacent edges must NOT snap shut
    parcels = [
        InputParcelGeom(41, "41", box(450000.0, 2005000.0, 450100.0, 2005100.0)),
        InputParcelGeom(42, "42", box(450100.2, 2005000.0, 450200.0, 2005100.0)),
    ]
    # Also test rotated coordinate ordering to prove canonical loop determinism
    rotated_coords_41 = Polygon(
        [(450000.0, 2005100.0), (450000.0, 2005000.0), (450100.0, 2005000.0), (450100.0, 2005100.0)]
    )
    r1 = build_no_move_planar_graph(parcels, near_miss_probe_m=0.50)
    r2 = build_no_move_planar_graph(
        [InputParcelGeom(42, "42", box(450100.2, 2005000.0, 450200.0, 2005100.0)), InputParcelGeom(41, "41", rotated_coords_41)],
        near_miss_probe_m=0.50,
    )

    assert r1.max_input_vertex_shift_m == 0.0
    assert sum(1 for e in r1.edges if e.is_shared) == 0  # Gap stayed open!
    assert r1.near_miss_vertex_pairs == 2  # Exactly 2 facing corner pairs at y=2005000 and y=2005100
    assert r1.graph_hash == r2.graph_hash  # Strictly deterministic regardless of input order or ring start
