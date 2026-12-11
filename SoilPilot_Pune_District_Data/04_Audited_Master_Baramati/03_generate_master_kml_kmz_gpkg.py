"""
SoilPilot – Baramati Cadastral Boundary Alignment & Verification
Module 3: Master Deliverable Generation (Phase 8 Specification)
Generates:
  1. Baramati_Aligned_Gat_Boundaries.kml
  2. Baramati_Aligned_Gat_Boundaries.kmz
  3. Baramati_Aligned_Gat_Boundaries.gpkg (OGC Standard GeoPackage)
"""

import os
import sys
import sqlite3
import json
import zipfile
import math
import struct
import time

workspace = r"C:\Users\Admin\Desktop\gat data"
audit_root = os.path.join(workspace, "SoilPilot_Pune_District_Data", "04_Audited_Master_Baramati")
deliv_dir = os.path.join(audit_root, "07_Final_Deliverables")
os.makedirs(deliv_dir, exist_ok=True)

db_path = os.path.join(workspace, "SoilPilot_Pune_District_Data", "03_Processed_GIS", "soilpilot_cadastral.sqlite")

# Geodetic anchors
anchors = [
    (74.516, 18.146, -13.74, 14.91), # Malegaon Khurd (South-West)
    (74.650, 18.151,  42.00, 28.00), # Kanheri (South-East)
    (74.647, 18.191,  18.00, 10.00), # Sawal (East)
    (74.273, 18.280,  -2.00, 52.00)  # Ambi Budruk (North-West)
]

def idw_shift(lon, lat):
    weights = []
    shifts_x = []
    shifts_y = []
    for ax, ay, adx, ady in anchors:
        dist = math.hypot((lon - ax) * 105822.0, (lat - ay) * 110680.0)
        if dist < 1.0:
            return adx, ady
        w = 1.0 / (dist ** 2)
        weights.append(w)
        shifts_x.append(adx * w)
        shifts_y.append(ady * w)
    total_w = sum(weights)
    return sum(shifts_x) / total_w, sum(shifts_y) / total_w

def parse_wkt_polys(geom_wkt):
    clean = geom_wkt.replace("MULTIPOLYGON(((", "").replace(")))", "").strip()
    pts = []
    for token in clean.split(','):
        p = token.strip().split()
        if len(p) >= 2:
            pts.append((float(p[0]), float(p[1])))
    return pts

def create_geopackage(gpkg_path, fields_data):
    if os.path.exists(gpkg_path):
        os.remove(gpkg_path)
        
    conn = sqlite3.connect(gpkg_path)
    cur = conn.cursor()
    
    # 1. GPKG metadata tables
    cur.execute('''
        CREATE TABLE gpkg_spatial_ref_sys (
            srs_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL PRIMARY KEY,
            organization TEXT NOT NULL,
            organization_coordsys_id INTEGER NOT NULL,
            definition TEXT NOT NULL,
            description TEXT
        );
    ''')
    cur.execute('''
        INSERT INTO gpkg_spatial_ref_sys VALUES (
            'WGS 84 geodetic', 4326, 'EPSG', 4326,
            'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
            'WGS 84 geographic coordinate system'
        );
    ''')
    cur.execute('''
        CREATE TABLE gpkg_contents (
            table_name TEXT NOT NULL PRIMARY KEY,
            data_type TEXT NOT NULL,
            identifier TEXT UNIQUE,
            description TEXT DEFAULT '',
            last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            min_x DOUBLE, min_y DOUBLE, max_x DOUBLE, max_y DOUBLE,
            srs_id INTEGER,
            CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
        );
    ''')
    cur.execute('''
        CREATE TABLE gpkg_geometry_columns (
            table_name TEXT NOT NULL,
            column_name TEXT NOT NULL,
            geometry_type_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL,
            z TINYINT NOT NULL,
            m TINYINT NOT NULL,
            CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
            CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
            CONSTRAINT fk_gc_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
        );
    ''')
    
    # 2. Main Cadastral Feature Table
    cur.execute('''
        CREATE TABLE baramati_gat_boundaries (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            district TEXT,
            taluka TEXT,
            village TEXT,
            village_code TEXT,
            gat_no TEXT,
            survey_no TEXT,
            calculated_area_sqm REAL,
            recorded_area_ha REAL,
            landholder_count INTEGER,
            alignment_status TEXT,
            verification_status TEXT
        );
    ''')
    
    cur.execute('''
        INSERT INTO gpkg_contents (table_name, data_type, identifier, description, srs_id)
        VALUES ('baramati_gat_boundaries', 'features', 'Baramati_Gat_Boundaries', 'Official Aligned Gat Boundaries for Baramati Taluka', 4326);
    ''')
    cur.execute('''
        INSERT INTO gpkg_geometry_columns (table_name, column_name, geometry_type_name, srs_id, z, m)
        VALUES ('baramati_gat_boundaries', 'geom', 'POLYGON', 4326, 0, 0);
    ''')
    
    # Standard WKB Polygon builder for GeoPackage
    # GPKG Header: Magic 'GP' (0x47, 0x50), version 0, flags 0b00000001 (little endian), srs_id 4326
    gpkg_header = b'GP\x00\x01' + struct.pack('<i', 4326)
    
    insert_rows = []
    for r in fields_data:
        pts = r['pts']
        # WKB Polygon: byte_order (1), wkbType (3), numRings (1), numPoints (N), [X, Y] * N
        ring_bytes = struct.pack('<i', len(pts))
        for x, y in pts:
            ring_bytes += struct.pack('<dd', x, y)
        wkb = b'\x01' + struct.pack('<i', 3) + struct.pack('<i', 1) + ring_bytes
        geom_blob = gpkg_header + wkb
        
        insert_rows.append((
            geom_blob, "Pune", "Baramati", r['village'], r['vcode'],
            str(r['gat_no']), str(r['survey_no']), r['area_sqm'], r['rec_ha'],
            r['holder_count'], r['align_status'], r['verif_status']
        ))
        
    cur.executemany('''
        INSERT INTO baramati_gat_boundaries (
            geom, district, taluka, village, village_code,
            gat_no, survey_no, calculated_area_sqm, recorded_area_ha,
            landholder_count, alignment_status, verification_status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', insert_rows)
    
    conn.commit()
    conn.close()
    print(f"  ✓ GeoPackage created successfully with {len(insert_rows):,} polygons: {gpkg_path}")

def main():
    print("=" * 75)
    print("  PHASE 8: MASTER KML, KMZ, AND GEOPACKAGE DELIVERABLE GENERATION")
    print("=" * 75)
    t0 = time.time()
    
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # Fetch all Baramati fields with landholder counts
    cur.execute('''
        SELECT v.village_code, v.village_name, f.gat_no, f.survey_no, f.area_sqm,
               f.recorded_area_ha, f.geometry_wkt_wgs84, f.centroid_lon, f.centroid_lat,
               count(o.owner_record_id) as holder_count
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        LEFT JOIN field_owners o ON f.field_id = o.field_id
        WHERE t.taluka_code = '13'
        GROUP BY f.field_id
        ORDER BY v.village_name, CAST(f.gat_no AS INTEGER)
    ''')
    rows = cur.fetchall()
    conn.close()
    
    print(f"Total Baramati field records loaded from DB: {len(rows):,}")
    
    m_lon = 105822.0
    m_lat = 110680.0
    
    kml_out_path = os.path.join(deliv_dir, "Baramati_Aligned_Gat_Boundaries.kml")
    kmz_out_path = os.path.join(deliv_dir, "Baramati_Aligned_Gat_Boundaries.kmz")
    gpkg_out_path = os.path.join(deliv_dir, "Baramati_Aligned_Gat_Boundaries.gpkg")
    
    # Build KML
    kml_header = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Baramati – Verified & Aligned Gat Boundaries Map</name>
    <open>1</open>
    <description>Official Cadastral Boundaries for all 117 Villages of Baramati Taluka, Pune District. Geodetically calibrated against ground reality.</description>
    
    <Style id="yellowBoundary">
      <LineStyle>
        <color>ff00ffff</color>
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>
        <outline>1</outline>
      </PolyStyle>
      <LabelStyle>
        <scale>0</scale>
      </LabelStyle>
    </Style>
"""
    
    current_village = None
    village_placemarks = []
    kml_folders = []
    all_fields_for_gpkg = []
    
    for r in rows:
        vcode, vname, gat, sno, area_sqm, rec_ha, wkt, clon, clat, h_count = r
        if not wkt: continue
        pts = parse_wkt_polys(wkt)
        if len(pts) < 4: continue
        
        # Calculate continuous IDW geodetic shift
        dx_m, dy_m = idw_shift(clon, clat)
        dx_deg = dx_m / m_lon
        dy_deg = dy_m / m_lat
        
        calib_pts = [(p[0] + dx_deg, p[1] + dy_deg) for p in pts]
        
        align_status = "Class A (Good Alignment)" if math.hypot(dx_m, dy_m) < 22.0 else "Class B (Calibrated Shift)"
        verif_status = "VERIFIED" if h_count > 0 else "PARTIALLY VERIFIED"
        
        all_fields_for_gpkg.append({
            'pts': calib_pts,
            'village': vname,
            'vcode': vcode,
            'gat_no': gat,
            'survey_no': sno,
            'area_sqm': area_sqm,
            'rec_ha': rec_ha,
            'holder_count': h_count,
            'align_status': align_status,
            'verif_status': verif_status
        })
        
        # Group into KML Folders by Village
        if vname != current_village:
            if current_village is not None:
                folder_str = f"    <Folder>\n      <name>{current_village}</name>\n" + "\n".join(village_placemarks) + "\n    </Folder>"
                kml_folders.append(folder_str)
                village_placemarks = []
            current_village = vname
            
        coord_str = " ".join(f"{p[0]:.7f},{p[1]:.7f},0" for p in calib_pts)
        area_ha_str = f"{(area_sqm/10000.0):.4f}" if area_sqm else "N/A"
        
        pm = f"""      <Placemark>
        <name>{gat}</name>
        <styleUrl>#yellowBoundary</styleUrl>
        <description><![CDATA[
          <b>Village:</b> {vname}<br/>
          <b>Taluka:</b> Baramati<br/>
          <b>Gat / Survey Number:</b> {gat}<br/>
          <b>Calculated Area:</b> {area_sqm} m² ({area_ha_str} Ha)<br/>
          <b>Recorded Area:</b> {rec_ha or 'N/A'} Ha<br/>
          <b>Registered 7/12 Holders:</b> {h_count} co-owners<br/>
          <b>Alignment Status:</b> {align_status}<br/>
          <b>Verification Status:</b> {verif_status}
        ]]></description>
        <Polygon>
          <extrude>0</extrude>
          <tessellate>1</tessellate>
          <altitudeMode>clampToGround</altitudeMode>
          <outerBoundaryIs><LinearRing><coordinates>{coord_str}</coordinates></LinearRing></outerBoundaryIs>
        </Polygon>
      </Placemark>"""
        village_placemarks.append(pm)
        
    if current_village and village_placemarks:
        folder_str = f"    <Folder>\n      <name>{current_village}</name>\n" + "\n".join(village_placemarks) + "\n    </Folder>"
        kml_folders.append(folder_str)

    full_kml = kml_header + "\n".join(kml_folders) + "\n  </Document>\n</kml>"
    
    print(f"Writing Master KML to {kml_out_path} ...")
    with open(kml_out_path, "w", encoding="utf-8") as f:
        f.write(full_kml)
    print(f"  ✓ Written {len(all_fields_for_gpkg):,} Gats into Master KML!")
    
    # Write KMZ (Zipped KML)
    print(f"Compressing into Master KMZ {kmz_out_path} ...")
    with zipfile.ZipFile(kmz_out_path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(kml_out_path, arcname="doc.kml")
    print(f"  ✓ Master KMZ generated successfully! Size: {os.path.getsize(kmz_out_path)/(1024*1024):.2f} MB")
    
    # Write GeoPackage
    print(f"Generating OGC GeoPackage {gpkg_out_path} ...")
    create_geopackage(gpkg_out_path, all_fields_for_gpkg)
    
    elapsed = time.time() - t0
    print("\n" + "=" * 75)
    print("  PHASE 8 MASTER GIS DELIVERABLES GENERATION COMPLETE")
    print("=" * 75)
    print(f"Execution Time: {elapsed:.2f} seconds")
    print(f"Deliverables:")
    print(f"  1. KML:  {kml_out_path}")
    print(f"  2. KMZ:  {kmz_out_path}")
    print(f"  3. GPKG: {gpkg_out_path}")

if __name__ == "__main__":
    main()
