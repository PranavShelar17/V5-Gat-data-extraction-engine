r"""
Step 8 QGIS Topological GPKG <-> All Deliverables Synchronizer + Ready-to-Open QGIS Project Generator:

When you inspect or fine-tune any shared parcel vertex inside QGIS (with Topological Editing ON + Google Satellite
underlay), save your edits in Baramati_Aligned_Gat_Boundaries.gpkg and run this script:
  1. Reads Baramati_Aligned_Gat_Boundaries.gpkg (handling standard & extended GeoPackage WKB geometry headers).
  2. Automatically detects which villages were edited in QGIS vs untouched.
  3. Re-validates geometry, computes exact UTM (EPSG:32643) area, and preserves 100% of 7/12 landholder metadata.
  4. Rebuilds affected village .kml / .json.gz checkpoints, then runs 06_package_master_deliverables.py & 07_export_per_gat_kmls.py
     so Master KML/KMZ, Baramati_Whole_Aligned_Gat_Map.kmz, and all 51,924+ individual Gat_<no>.kml files stay 100% synchronized!

Also generates Baramati_Topological_Editor.qgs next to the GPKG so double-clicking opens Google Satellite +
color-coded Gat layers + Topological Editing pre-enabled out of the box.
"""

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict

import numpy as np
from shapely import wkb as shapely_wkb
from shapely.geometry import Polygon
from shapely.validation import make_valid

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
VILLAGES_DIR = os.path.join(AI_ROOT, "outputs", "baramati_117_villages")
DEFAULT_GPKG = r"C:\Users\Admin\Desktop\gat data exction as per taluk\kml of baramati\New_Aligned_Baramati_Boundaries\Baramati_Aligned_Gat_Boundaries.gpkg"

sys.path.insert(0, AI_ROOT)
from alignment_core import _extract_dominant_polygon, export_village_outputs, utm_ring  # noqa: E402
from geo_utils import load_all_baramati_owners  # noqa: E402


def decode_gpkg_geom(blob: bytes):
    """Decodes an OGC GeoPackage binary geometry blob (GP header + optional envelope + WKB) into Shapely."""
    if blob is None or len(blob) < 8:
        return None
    if blob[:2] != b"GP":
        return shapely_wkb.loads(blob)
    flags = blob[3]
    env_indicator = (flags >> 1) & 0x07
    env_sizes = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}
    offset = 8 + env_sizes.get(env_indicator, 0)
    return shapely_wkb.loads(blob[offset:])


def _geom_digest(features: list[dict]) -> str:
    h = hashlib.sha256()
    for ft in features:
        h.update(f"{ft['kind']}|{ft['gat_no']}|".encode("utf-8"))
        for r in ft["rings_ll"]:
            for pt in r:
                h.update(f"{round(pt[0], 6)},{round(pt[1], 6)};".encode("ascii"))
    return h.hexdigest()


def write_qgis_editor_project(gpkg_path: str) -> str:
    """Writes a pre-configured QGIS 3 project (.qgs) with Google Satellite + Topological Editing ON."""
    out_qgs = os.path.join(os.path.dirname(gpkg_path), "Baramati_Topological_Editor.qgs")
    gpkg_basename = os.path.basename(gpkg_path)
    qgs_xml = f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis projectname="Baramati 117 Villages - Topological Alignment Editor" version="3.34.0-Prizren">
  <homePath path=""/>
  <title>Baramati 117 Villages - Topological Alignment Editor</title>
  <projectCrs>
    <spatialrefsys nativeFormat="Wkt">
      <authid>EPSG:3857</authid>
    </spatialrefsys>
  </projectCrs>
  <properties>
    <Digitizing>
      <TopologicalEditing type="int">1</TopologicalEditing>
      <AvoidIntersectionsMode type="int">0</AvoidIntersectionsMode>
    </Digitizing>
    <SnappingMode type="QString">advanced</SnappingMode>
  </properties>
  <snapping-settings enabled="1" intersection-snapping="1" mode="2" scaleDependencyMode="0" self-snapping="0" tolerance="12" type="1" unit="1"/>
  <layerorder>
    <layer id="baramati_gat_boundaries_main"/>
    <layer id="google_satellite_xyz"/>
  </layerorder>
  <projectlayers>
    <maplayer autoRefreshEnabled="0" hasScaleBasedVisibilityFlag="0" maxScale="0" minScale="1e+08" refreshOnNotifyEnabled="0" styleCategories="AllStyleCategories" type="raster">
      <id>google_satellite_xyz</id>
      <datasource>type=xyz&amp;url=https://mt1.google.com/vt/lyrs%3Ds%26x%3D%7Bx%7D%26y%3D%7By%7D%26z%3D%7Bz%7D&amp;zmax=20&amp;zmin=0</datasource>
      <layername>Google Satellite (Live)</layername>
      <srs>
        <spatialrefsys nativeFormat="Wkt">
          <authid>EPSG:3857</authid>
        </spatialrefsys>
      </srs>
      <provider>wms</provider>
    </maplayer>
    <maplayer autoRefreshEnabled="0" geometry="Polygon" hasScaleBasedVisibilityFlag="0" maxScale="0" minScale="1e+08" readOnly="0" refreshOnNotifyEnabled="0" styleCategories="AllStyleCategories" type="vector" wkbType="Polygon">
      <id>baramati_gat_boundaries_main</id>
      <datasource>./{gpkg_basename}|layername=baramati_gat_boundaries</datasource>
      <layername>Baramati Aligned Gat Boundaries (117 Villages)</layername>
      <provider encoding="UTF-8">ogr</provider>
      <srs>
        <spatialrefsys nativeFormat="Wkt">
          <authid>EPSG:4326</authid>
        </spatialrefsys>
      </srs>
      <renderer-v2 attr="category" enableorderby="0" referencescale="-1" symbollevels="0" type="categorizedSymbol">
        <categories>
          <category render="true" symbol="0" value="SQLITE_GAT" label="Official 7/12 Gat (Yellow)"/>
          <category render="true" symbol="1" value="USER_MANUAL_BENCHMARK" label="Malegaon Khurd Benchmark (Yellow)"/>
          <category render="true" symbol="2" value="SPLIT_GAT_RECOVERED" label="Recovered Split Gat (Amber)"/>
          <category render="true" symbol="3" value="UNNUMBERED_WMS_PARCEL" label="Road / River / Canal / Public (Cyan)"/>
        </categories>
        <symbols>
          <symbol alpha="1" clip_to_extent="1" force_rhr="0" name="0" type="fill">
            <layer class="SimpleLine" enabled="1" locked="0" pass="0">
              <Option type="Map">
                <Option name="line_color" type="QString" value="255,255,0,255"/>
                <Option name="line_width" type="QString" value="0.45"/>
              </Option>
            </layer>
          </symbol>
          <symbol alpha="1" clip_to_extent="1" force_rhr="0" name="1" type="fill">
            <layer class="SimpleLine" enabled="1" locked="0" pass="0">
              <Option type="Map">
                <Option name="line_color" type="QString" value="255,255,0,255"/>
                <Option name="line_width" type="QString" value="0.45"/>
              </Option>
            </layer>
          </symbol>
          <symbol alpha="1" clip_to_extent="1" force_rhr="0" name="2" type="fill">
            <layer class="SimpleLine" enabled="1" locked="0" pass="0">
              <Option type="Map">
                <Option name="line_color" type="QString" value="255,191,0,255"/>
                <Option name="line_width" type="QString" value="0.42"/>
              </Option>
            </layer>
          </symbol>
          <symbol alpha="1" clip_to_extent="1" force_rhr="0" name="3" type="fill">
            <layer class="SimpleLine" enabled="1" locked="0" pass="0">
              <Option type="Map">
                <Option name="line_color" type="QString" value="0,255,255,255"/>
                <Option name="line_width" type="QString" value="0.38"/>
              </Option>
            </layer>
          </symbol>
        </symbols>
      </renderer-v2>
      <labeling type="simple">
        <settings>
          <text-style fieldName="gat_no" fontSize="8" textColor="255,255,255,255">
            <text-buffer bufferColor="0,0,0,255" bufferDraw="1" bufferSize="0.8"/>
          </text-style>
        </settings>
      </labeling>
    </maplayer>
  </projectlayers>
  <mapcanvas name="theMapCanvas">
    <destinationsrs>
      <spatialrefsys nativeFormat="Wkt">
        <authid>EPSG:3857</authid>
      </spatialrefsys>
    </destinationsrs>
    <extent>
      <xmin>8265000</xmin><ymin>2045000</ymin><xmax>8325000</xmax><ymax>2090000</ymax>
    </extent>
  </mapcanvas>
</qgis>
"""
    with open(out_qgs, "w", encoding="utf-8") as f:
        f.write(qgs_xml)
    return out_qgs


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync edited GPKG back to all KML/KMZ/Per-Gat/CSV deliverables.")
    parser.add_argument("--gpkg", default=DEFAULT_GPKG, help="Path to Baramati_Aligned_Gat_Boundaries.gpkg")
    parser.add_argument("--only-qgs", action="store_true", help="Only write Baramati_Topological_Editor.qgs and exit")
    parser.add_argument("--no-repackage", action="store_true", help="Update village .json.gz/.kml checkpoints only without running 06/07")
    args = parser.parse_args()

    qgs_path = write_qgis_editor_project(args.gpkg)
    print(f"Wrote QGIS Topological Editor Project: {qgs_path}")
    if args.only_qgs:
        return

    if not os.path.exists(args.gpkg):
        raise FileNotFoundError(f"GPKG not found: {args.gpkg}")

    t0 = time.time()
    owners_lookup = load_all_baramati_owners()

    conn = sqlite3.connect(args.gpkg)
    rows = conn.execute("""
        SELECT village, village_code, gat_no, category, recorded_area_ha, geom
        FROM baramati_gat_boundaries
        ORDER BY fid
    """).fetchall()
    conn.close()

    by_village: dict[str, list[tuple]] = defaultdict(list)
    for v_en, v_code, gat_no, cat, rec_ha, geom_blob in rows:
        by_village[str(v_en)].append((str(v_code), str(gat_no), str(cat), rec_ha, geom_blob))

    updated_villages = []
    for v_en, v_rows in sorted(by_village.items()):
        gz_path = os.path.join(VILLAGES_DIR, f"{v_en}.json.gz")
        kml_path = os.path.join(VILLAGES_DIR, f"{v_en}.kml")
        old_pkg = None
        if os.path.exists(gz_path):
            with gzip.open(gz_path, "rt", encoding="utf-8") as gz:
                old_pkg = json.load(gz)

        v_code = v_rows[0][0]
        v_mr = old_pkg["audit"]["village_mr"] if old_pkg else v_en

        records, utm_polys, new_feats_cmp = [], [], []
        for _, gat_no, cat, rec_ha, blob in v_rows:
            g = decode_gpkg_geom(blob)
            if g is None or g.is_empty:
                continue
            if not g.is_valid:
                g = _extract_dominant_polygon(make_valid(g))
            elif g.geom_type != "Polygon":
                g = _extract_dominant_polygon(g)
            if g is None or g.geom_type != "Polygon" or g.is_empty:
                continue

            ext_ll = [[round(float(x), 7), round(float(y), 7)] for x, y in g.exterior.coords]
            ints_ll = [[[round(float(x), 7), round(float(y), 7)] for x, y in ir.coords] for ir in g.interiors]
            rings_ll = [ext_ll] + ints_ll

            ometa = owners_lookup.get((v_code, gat_no)) if cat != "UNNUMBERED_WMS_PARCEL" else None
            records.append({
                "kind": cat,
                "gat_no": gat_no,
                "owners": ometa["owners"] if ometa else [],
                "recorded_area_ha": ometa.get("recorded_area_ha") if ometa else rec_ha,
            })
            utm_polys.append([utm_ring(np.array(r, dtype=np.float64)) for r in rings_ll])
            new_feats_cmp.append({"kind": cat, "gat_no": gat_no, "rings_ll": rings_ll})

        # Skip overwriting unchanged checkpoints so V2/Benchmark audit metadata stays exact
        if old_pkg is not None and _geom_digest(old_pkg["features"]) == _geom_digest(new_feats_cmp):
            continue

        old_au = old_pkg["audit"] if old_pkg else {}
        extra_meta = {
            "wms_ok": old_au.get("wms_ok", True),
            "cov_before_pct": old_au.get("cov_before_pct"),
            "cov_after_pct": old_au.get("cov_after_pct"),
            "edge_match_raw": old_au.get("edge_match_raw"),
            "edge_match_final": old_au.get("edge_match_final"),
            "edge_gain_pct": old_au.get("edge_gain_pct"),
            "tps_nodes": old_au.get("tps_nodes", 0),
            "global_shift_m": old_au.get("global_shift_m", [0.0, 0.0]),
            "runtime_sec": round(time.time() - t0, 1),
            "method": "QGIS_TOPOLOGICAL_SYNC",
        }
        export_village_outputs(v_mr, v_en, v_code, records, utm_polys, kml_path, gz_path, extra_meta)
        updated_villages.append(v_en)

    print(f"GPKG Sync scanned {len(by_village)} villages | updated={len(updated_villages)} edited villages: {updated_villages}")
    if updated_villages and not args.no_repackage:
        py = sys.executable
        subprocess.run([py, os.path.join(AI_ROOT, "06_package_master_deliverables.py")], check=True)
        subprocess.run([py, os.path.join(AI_ROOT, "07_export_per_gat_kmls.py")], check=True)


if __name__ == "__main__":
    main()
