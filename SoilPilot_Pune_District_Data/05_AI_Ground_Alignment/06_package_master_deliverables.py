r"""
Step 4 Packaging Engine: Compiles all 117 processed Baramati village deliverables from
05_AI_Ground_Alignment/outputs/baramati_117_villages/ into:
  1. 117 individual village .kml files
  2. Master Baramati_Aligned_Gat_Boundaries.kml & .kmz
  3. OGC GeoPackage Baramati_Aligned_Gat_Boundaries.gpkg (EPSG:4326, preserving holes & categories)
  4. Baramati_117_AI_Alignment_Audit.csv & README.txt
in BOTH:
  - C:\Users\Admin\Desktop\gat data exction as per taluk\kml of baramati\New_Aligned_Baramati_Boundaries\
  - C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\04_Audited_Master_Baramati\07_Final_Deliverables\
"""

import csv
import gzip
import json
import os
import re
import shutil
import sqlite3
import struct
import sys
import time
import zipfile
from xml.sax.saxutils import escape as xml_escape

from shapely.geometry import Polygon

AI_ROOT = r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
VILLAGES_DIR = os.path.join(AI_ROOT, "outputs", "baramati_117_villages")
sys.path.insert(0, AI_ROOT)
from geo_utils import format_holders_summary, load_all_baramati_owners  # noqa: E402

TARGET_FOLDERS = [
    r"C:\Users\Admin\Desktop\gat data exction as per taluk\kml of baramati\New_Aligned_Baramati_Boundaries",
    r"C:\Users\Admin\Desktop\gat data exction as per taluk\SoilPilot_Pune_District_Data\04_Audited_Master_Baramati\07_Final_Deliverables",
]


def build_gpkg(gpkg_path: str, all_features: list[dict]) -> None:
    if os.path.exists(gpkg_path):
        os.remove(gpkg_path)
    conn = sqlite3.connect(gpkg_path)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE gpkg_spatial_ref_sys (
            srs_name TEXT NOT NULL, srs_id INTEGER NOT NULL PRIMARY KEY,
            organization TEXT NOT NULL, organization_coordsys_id INTEGER NOT NULL,
            definition TEXT NOT NULL, description TEXT
        );
    """)
    cur.execute("""
        INSERT INTO gpkg_spatial_ref_sys VALUES (
            'WGS 84 geodetic', 4326, 'EPSG', 4326,
            'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
            'WGS 84 geographic coordinate system'
        );
    """)
    cur.execute("""
        CREATE TABLE gpkg_contents (
            table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL,
            identifier TEXT UNIQUE, description TEXT DEFAULT '',
            last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE, srs_id INTEGER,
            CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
        );
    """)
    cur.execute("""
        CREATE TABLE gpkg_geometry_columns (
            table_name TEXT NOT NULL, column_name TEXT NOT NULL,
            geometry_type_name TEXT NOT NULL, srs_id INTEGER NOT NULL,
            z TINYINT NOT NULL, m TINYINT NOT NULL,
            CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
            CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
            CONSTRAINT fk_gc_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
        );
    """)
    cur.execute("""
        CREATE TABLE baramati_gat_boundaries (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            district TEXT,
            taluka TEXT,
            village TEXT,
            village_code TEXT,
            gat_no TEXT,
            category TEXT,
            calculated_area_sqm REAL,
            recorded_area_ha REAL,
            landholder_count INTEGER,
            khata_numbers TEXT,
            landholders TEXT
        );
    """)

    gpkg_header = b"GP\x00\x01" + struct.pack("<i", 4326)
    min_x, min_y, max_x, max_y = 999.0, 999.0, -999.0, -999.0
    rows_ins = []

    for ft in all_features:
        rings = ft["rings_ll"]
        if not rings or len(rings[0]) < 4:
            continue
        wkb_parts = [b"\x01", struct.pack("<i", 3), struct.pack("<i", len(rings))]
        for r in rings:
            wkb_parts.append(struct.pack("<i", len(r)))
            for x, y in r:
                if x < min_x: min_x = x
                if x > max_x: max_x = x
                if y < min_y: min_y = y
                if y > max_y: max_y = y
                wkb_parts.append(struct.pack("<dd", x, y))
        blob = gpkg_header + b"".join(wkb_parts)
        rows_ins.append((
            blob, "Pune", "Baramati", ft["village_en"], ft["village_code"],
            ft["gat_no"], ft["kind"], ft["area_sqm"], ft.get("recorded_area_ha"),
            ft.get("owners_count", 0), ft.get("khata_numbers", ""), ft.get("landholders", "")
        ))

    cur.execute(
        "INSERT INTO gpkg_contents (table_name, data_type, identifier, description, min_x, min_y, max_x, max_y, srs_id) VALUES (?, 'features', ?, ?, ?, ?, ?, ?, 4326)",
        ("baramati_gat_boundaries", "Baramati_Full_BhuNaksha_AI_Aligned", "All 117 Baramati Villages (Full BhuNaksha WMS Recovery + AI Bund Snapping)", min_x, min_y, max_x, max_y),
    )
    cur.execute("INSERT INTO gpkg_geometry_columns VALUES ('baramati_gat_boundaries', 'geom', 'POLYGON', 4326, 0, 0)")
    cur.executemany(
        "INSERT INTO baramati_gat_boundaries (geom, district, taluka, village, village_code, gat_no, category, calculated_area_sqm, recorded_area_ha, landholder_count, khata_numbers, landholders) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        rows_ins,
    )
    conn.commit()
    conn.close()


def main() -> None:
    print("=" * 72)
    print("PACKAGING ALL 117 AI-ALIGNED + FULL BHUNAKSHA BARAMATI DELIVERABLES")
    print("=" * 72)
    t0 = time.time()

    gz_files = sorted(f for f in os.listdir(VILLAGES_DIR) if f.endswith(".json.gz"))
    print(f"Found {len(gz_files)} completed village checkpoints.")
    owners_lookup = load_all_baramati_owners()
    print(f"Loaded 7/12 holder metadata for {len(owners_lookup):,} Baramati Gats.")

    audits = []
    all_gpkg_features = []
    village_folders_xml = []

    master_header = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Baramati – Complete BhuNaksha + AI Ground-Aligned Gat Boundaries (117 Villages)</name>
    <open>1</open>
    <description>All 117 Baramati villages aligned using V3 Water+Corridor-First Detection + Edge-to-Edge Multi-Sheet TPS + Shared-Topology Shoreline/Curb Snapping, including recovered split &amp; road/river/canal BhuNaksha parcels and full 7/12 landholder names.</description>
    <Style id="yellowGat">
      <LineStyle><color>ff00ffff</color><width>2.2</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="amberSplit">
      <LineStyle><color>ff00bfff</color><width>2.0</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="cyanPublic">
      <LineStyle><color>ffffff00</color><width>1.4</width></LineStyle>
      <PolyStyle><fill>0</fill><outline>1</outline></PolyStyle>
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>00ffffff</color><scale>0</scale></LabelStyle>
    </Style>
    <Style id="gatLabelPin">
      <IconStyle><scale>0</scale></IconStyle>
      <LabelStyle><color>ffffffff</color><scale>0.75</scale></LabelStyle>
    </Style>
"""

    for gz_name in gz_files:
        with gzip.open(os.path.join(VILLAGES_DIR, gz_name), "rt", encoding="utf-8") as gz:
            pkg = json.load(gz)
        au = pkg["audit"]
        audits.append(au)
        v_en, v_mr, v_code = au["village_en"], au["village_mr"], str(au["village_code"])

        pms_xml = []
        label_pms_xml = []
        for ft in pkg["features"]:
            gat_str = str(ft["gat_no"])
            kind = ft["kind"]
            owner_meta = owners_lookup.get((v_code, gat_str)) if kind != "UNNUMBERED_WMS_PARCEL" else None
            holders = owner_meta["owners"] if owner_meta else []
            rec_ha = owner_meta.get("recorded_area_ha") if owner_meta else ft.get("recorded_area_ha")
            names_joined, khatas_joined, snippet_prev, holders_html = format_holders_summary(holders)

            all_gpkg_features.append({
                **ft,
                "village_en": v_en,
                "village_code": v_code,
                "recorded_area_ha": rec_ha,
                "owners_count": len(holders) if owner_meta is not None else ft.get("owners_count", 0),
                "khata_numbers": khatas_joined,
                "landholders": names_joined,
            })
            rings = ft["rings_ll"]
            if not rings:
                continue
            outer_str = " ".join(f"{p[0]},{p[1]},0" for p in rings[0])
            poly_parts = [
                f"<Polygon><extrude>0</extrude><tessellate>1</tessellate><altitudeMode>clampToGround</altitudeMode>"
                f"<outerBoundaryIs><LinearRing><coordinates>{outer_str}</coordinates></LinearRing></outerBoundaryIs>"
            ]
            for ir in rings[1:]:
                in_str = " ".join(f"{p[0]},{p[1]},0" for p in ir)
                poly_parts.append(f"<innerBoundaryIs><LinearRing><coordinates>{in_str}</coordinates></LinearRing></innerBoundaryIs>")
            poly_parts.append("</Polygon>")

            style_ref = "#yellowGat" if kind in ("SQLITE_GAT", "USER_MANUAL_BENCHMARK") else ("#amberSplit" if kind == "SPLIT_GAT_RECOVERED" else "#cyanPublic")
            area_ha = (ft["area_sqm"] or 0.0) / 10000.0
            rec_line = f"<b>7/12 Recorded Area:</b> {rec_ha:.4f} Ha<br/>" if rec_ha is not None else ""
            rec_str = f"{rec_ha:.4f}" if rec_ha is not None else ""
            pm_title = gat_str if kind == "UNNUMBERED_WMS_PARCEL" else f"Gat {gat_str}"
            pms_xml.append(
                f"      <Placemark><name>{xml_escape(pm_title)}</name>"
                f"<Snippet maxLines=\"2\">{xml_escape(snippet_prev)}</Snippet>"
                f"<styleUrl>{style_ref}</styleUrl>"
                f"<ExtendedData>"
                f"<Data name=\"Village\"><value>{xml_escape(v_en)}</value></Data>"
                f"<Data name=\"Gat_No\"><value>{xml_escape(gat_str)}</value></Data>"
                f"<Data name=\"Aligned_Area_Ha\"><value>{area_ha:.4f}</value></Data>"
                f"<Data name=\"Recorded_Area_Ha\"><value>{rec_str}</value></Data>"
                f"<Data name=\"Khata_Numbers\"><value>{xml_escape(khatas_joined)}</value></Data>"
                f"<Data name=\"Landholders\"><value>{xml_escape(names_joined)}</value></Data>"
                f"</ExtendedData>"
                f"<description><![CDATA[<b>Village:</b> {v_mr} ({v_en})<br/><b>Gat:</b> {gat_str}<br/>"
                f"<b>Aligned Area:</b> {ft['area_sqm']} m² ({area_ha:.4f} Ha)<br/>{rec_line}<b>Category:</b> {kind}"
                f"{holders_html}]]></description>"
                f"{''.join(poly_parts)}</Placemark>"
            )

            if kind != "UNNUMBERED_WMS_PARCEL":
                try:
                    rp = Polygon([(p[0], p[1]) for p in rings[0]], [[(p[0], p[1]) for p in r] for r in rings[1:]]).representative_point()
                    lx, ly = rp.x, rp.y
                except Exception:
                    lx = sum(p[0] for p in rings[0]) / len(rings[0])
                    ly = sum(p[1] for p in rings[0]) / len(rings[0])
                lbl_txt = f"{gat_str}*" if kind == "SPLIT_GAT_RECOVERED" else gat_str
                label_pms_xml.append(
                    f"        <Placemark><name>{xml_escape(lbl_txt)}</name><styleUrl>#gatLabelPin</styleUrl>"
                    f"<Point><coordinates>{lx:.7f},{ly:.7f},0</coordinates></Point></Placemark>"
                )

        lbl_folder = (
            f"      <Folder><name>Gat Number Labels ({len(label_pms_xml)} Pins - Toggle On/Off)</name><visibility>1</visibility>\n"
            + "\n".join(label_pms_xml)
            + "\n      </Folder>"
        )
        village_folders_xml.append(
            f"    <Folder><name>{xml_escape(v_en)} ({xml_escape(v_mr)})</name>\n"
            + "\n".join(pms_xml)
            + "\n"
            + lbl_folder
            + "\n    </Folder>"
        )

    master_kml_text = master_header + "\n".join(village_folders_xml) + "\n  </Document>\n</kml>\n"

    # Build primary master outputs in primary folder, then mirror cleanly
    primary_dir = TARGET_FOLDERS[0]
    os.makedirs(primary_dir, exist_ok=True)

    # 1. Copy all 117 individual village .kml files (enrich Malegaon_Khurd popup text with 7/12 holders cleanly)
    for gz_name in gz_files:
        v_en = gz_name.replace(".json.gz", "")
        src_kml = os.path.join(VILLAGES_DIR, f"{v_en}.kml")
        dst_kml = os.path.join(primary_dir, f"{v_en}.kml")
        if not os.path.exists(src_kml):
            continue
        if v_en == "Malegaon_Khurd":
            txt = open(src_kml, "r", encoding="utf-8").read()
            def _enrich_mmkh_pm(m):
                block = m.group(0)
                nm = re.search(r"<name>\s*([^<]+?)\s*</name>", block)
                if not nm:
                    return block
                gn = nm.group(1).replace("Gat", "").strip()
                hit = owners_lookup.get(("272500130317870000", gn))
                if not hit or not hit["owners"]:
                    return block
                _, _, _, h_html = format_holders_summary(hit["owners"])
                extra = f'<div style="padding:6px;font-family:Arial,sans-serif;font-size:12px;">{h_html}</div></body>'
                return block.replace("</body>", extra, 1)
            txt = re.sub(r"<Placemark\b.*?</Placemark>", _enrich_mmkh_pm, txt, flags=re.DOTALL)
            with open(dst_kml, "w", encoding="utf-8") as f:
                f.write(txt)
        else:
            shutil.copy2(src_kml, dst_kml)

    # 2. Write Master KML & KMZ & GPKG
    master_kml_path = os.path.join(primary_dir, "Baramati_Aligned_Gat_Boundaries.kml")
    master_kmz_path = os.path.join(primary_dir, "Baramati_Aligned_Gat_Boundaries.kmz")
    master_gpkg_path = os.path.join(primary_dir, "Baramati_Aligned_Gat_Boundaries.gpkg")
    audit_csv_path = os.path.join(primary_dir, "Baramati_117_AI_Alignment_Audit.csv")

    with open(master_kml_path, "w", encoding="utf-8") as f:
        f.write(master_kml_text)
    with zipfile.ZipFile(master_kmz_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.write(master_kml_path, arcname="doc.kml")
    build_gpkg(master_gpkg_path, all_gpkg_features)

    keys = sorted({k for a in audits for k in a.keys()})
    with open(audit_csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(audits)

    readme_txt = f"""# SOILPILOT - BARAMATI TALUKA (117 VILLAGES) FULL BHUNAKSHA + V3 WATER & CORRIDOR GROUND-ALIGNED BOUNDARIES
========================================================================================
Villages Packaged: {len(audits)} | Total Valid Polygons: {len(all_gpkg_features):,}
Includes:
  - Yellow Outlines: All official 7/12 Gats (with co-owner & Khata metadata)
  - Amber Outlines:  Recovered split Gat halves from official BhuNaksha WMS (across roads/streams)
  - Cyan Outlines:   Roads, rivers, streams, canals, gaothan & unnumbered BhuNaksha parcels (~99%+ coverage)
  - Folder 4 (inside each individual village .kml): Toggleable Gat Number Labels
  - Malegaon Khurd: Preserved verbatim from user's manual final_gat_mmkh.kmz gold benchmark
V3 Alignment Engine:
  - Single-Pass Neural Bund + Structural Curb/Shoreline (c_wall) + Ribbon Road (c_int) + Deep-Water (c_wat) Detector
  - Stage 4A V3 Water+Corridor Global Lock (+/-155m) + Edge-to-Edge 2-Pass Multi-Sheet TPS (260m -> 150m)
  - Stage 4B 3-Scale Annealed Shared-Topology Bund & Riverbank Snapping (EPSG:32643 -> EPSG:4326)
Human-in-the-Loop 100% Calibration Tools (optional for local/bare-soil polish):
  - Google Earth Paths/Pins -> python 05b_pin_calibrate_village.py --village <Name> --pins <pins.kml> --repackage
  - QGIS Topological Edit   -> Open Baramati_Topological_Editor.qgs, edit & save .gpkg, then run 08_gpkg_to_all_outputs.py
========================================================================================
"""
    with open(os.path.join(primary_dir, "README.txt"), "w", encoding="utf-8") as f:
        f.write(readme_txt)

    # Mirror Master files + audit to 07_Final_Deliverables, plus single Whole Baramati KML/KMZ directly in kml of baramati\
    sec_dir = TARGET_FOLDERS[1]
    os.makedirs(sec_dir, exist_ok=True)
    for fname in ["Baramati_Aligned_Gat_Boundaries.kml", "Baramati_Aligned_Gat_Boundaries.kmz", "Baramati_Aligned_Gat_Boundaries.gpkg", "Baramati_117_AI_Alignment_Audit.csv", "README.txt"]:
        shutil.copy2(os.path.join(primary_dir, fname), os.path.join(sec_dir, fname))

    kml_baramati_root = r"C:\Users\Admin\Desktop\gat data exction as per taluk\kml of baramati"
    shutil.copy2(master_kml_path, os.path.join(kml_baramati_root, "Baramati_Whole_Aligned_Gat_Map.kml"))
    shutil.copy2(master_kmz_path, os.path.join(kml_baramati_root, "Baramati_Whole_Aligned_Gat_Map.kmz"))
    per_gat_root = r"C:\Users\Admin\Desktop\gat data exction as per taluk\Baramati_Aligned_Gat_Data"
    if os.path.isdir(per_gat_root):
        shutil.copy2(master_kmz_path, os.path.join(per_gat_root, "00_Baramati_Master_Aligned_117.kmz"))

    tot_ha = sum(a.get("total_union_ha", 0) for a in audits)
    tot_split = sum(a.get("recovered_split_gats", 0) for a in audits)
    tot_pub = sum(a.get("recovered_public_unnumbered", 0) for a in audits)
    print(f"DONE in {time.time() - t0:.1f}s!")
    print(f"  Villages: {len(audits)} | Polygons: {len(all_gpkg_features):,} (+{tot_split:,} split Gats, +{tot_pub:,} road/river/public) | Union Area: {tot_ha:,.1f} Ha")
    print(f"  KMZ size: {os.path.getsize(master_kmz_path) / (1024*1024):.2f} MB | GPKG size: {os.path.getsize(master_gpkg_path) / (1024*1024):.2f} MB")


if __name__ == "__main__":
    main()
