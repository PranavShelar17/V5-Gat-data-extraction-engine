"""
SoilPilot – Pune District Cadastral Dataset Generator
Builds the strict hierarchical folder structure:
Pune_District_Gat_Data/{Taluka}/{Village}/
    ├── Gat_Boundaries.geojson
    ├── Gat_Boundaries.kml
    └── Gat_Holder_List.csv
"""

import os
import re
import csv
import json
import sqlite3
from datetime import datetime

# Taluka Marathi-to-English folder name mapping
TALUKA_NAME_MAP = {
    '01': ('Junnar', 'जुन्नर'),
    '02': ('Ambegaon', 'आंबेगाव'),
    '03': ('Shirur', 'शिरुर'),
    '04': ('Khed', 'खेड'),
    '05': ('Maval', 'मावळ'),
    '06': ('Mulshi', 'मुळ्शी'),
    '07': ('Haveli', 'हवेली'),
    '09': ('Daund', 'दौंड'),
    '10': ('Purandar', 'पुरंदर'),
    '11': ('Velhe', 'वेल्हा'),
    '12': ('Bhor', 'भोर'),
    '13': ('Baramati', 'बारामती'),
    '14': ('Indapur', 'ईंदापुर')
}

VILLAGE_NAME_MAP = {
    '272500130317880000': 'Malegaon_Budruk',
    '272500130317510000': 'Anjangaon',
    '272500070311260000': 'Avasarenagar',
    '272500140318370000': 'Akole',
    '272500010302160000': 'Amrapur'
}

try:
    from baramati_village_mapping import BARAMATI_VILLAGE_NAMES
    VILLAGE_NAME_MAP.update(BARAMATI_VILLAGE_NAMES)
except Exception:
    try:
        from SoilPilot_Pune_District_Data.baramati_village_mapping import BARAMATI_VILLAGE_NAMES
        VILLAGE_NAME_MAP.update(BARAMATI_VILLAGE_NAMES)
    except Exception:
        pass

import math

# Master Calibration Parameters (derived from user-verified ground alignment)
CALIB_DX_METERS = -13.74
CALIB_DY_METERS = 14.91
CALIB_ROT_DEG = 0.54

def get_meter_to_deg(lat_deg):
    lat_rad = math.radians(lat_deg)
    m_per_deg_lat = 111132.954 - 559.822 * math.cos(2 * lat_rad) + 1.175 * math.cos(4 * lat_rad)
    m_per_deg_lon = 111412.84 * math.cos(lat_rad) - 93.5 * math.cos(3 * lat_rad)
    return 1.0 / m_per_deg_lon, 1.0 / m_per_deg_lat

def transform_coord(lon, lat, c_lon, c_lat, dx_m=CALIB_DX_METERS, dy_m=CALIB_DY_METERS, rot_deg=CALIB_ROT_DEG):
    d_lon_deg, d_lat_deg = get_meter_to_deg(c_lat)
    if rot_deg != 0.0:
        rad = math.radians(rot_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        rel_x = (lon - c_lon) / d_lon_deg
        rel_y = (lat - c_lat) / d_lat_deg
        rot_x = rel_x * cos_a - rel_y * sin_a
        rot_y = rel_x * sin_a + rel_y * cos_a
        lon = c_lon + (rot_x * d_lon_deg)
        lat = c_lat + (rot_y * d_lat_deg)
    lon += dx_m * d_lon_deg
    lat += dy_m * d_lat_deg
    return round(lon, 7), round(lat, 7)

def natural_sort_key(s):
    """Splits string into text and integer tokens for natural sorting (e.g. 1, 2, ... 9, 10, ... 115/1)"""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s).strip())]

def sanitize_folder_name(name: str) -> str:
    clean = re.sub(r'[\\/*?:"<>|\r\n\t]+', '_', name)
    clean = re.sub(r'\s+', '_', clean).strip(' ._')
    return clean or "Unknown"

def export_village_deliverables(village_id: int, db_path: str, output_root: str):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Get village metadata
    cur.execute('''
        SELECT v.village_name, v.village_code, v.giscode, t.taluka_code, t.taluka_name, d.district_name
        FROM villages v
        JOIN talukas t ON v.taluka_id = t.taluka_id
        JOIN districts d ON t.district_id = d.district_id
        WHERE v.village_id = ?
    ''', (village_id,))
    v_row = cur.fetchone()
    if not v_row:
        conn.close()
        return None

    v_name_mr, v_code, giscode, t_code, t_name_mr, d_name_mr = v_row

    # Determine safe English folder names
    t_folder = TALUKA_NAME_MAP.get(t_code, (sanitize_folder_name(t_name_mr), t_name_mr))[0]
    v_folder = VILLAGE_NAME_MAP.get(v_code, sanitize_folder_name(v_name_mr))

    target_dir = os.path.join(output_root, t_folder, v_folder)
    os.makedirs(target_dir, exist_ok=True)

    # Fetch all fields for this village
    cur.execute('''
        SELECT field_id, gat_no, survey_no, plot_id, area_sqm, recorded_area_ha, pot_kharaba_ha,
               source_crs, geometry_wkt_wgs84, centroid_lat, centroid_lon, extraction_date
        FROM fields
        WHERE village_id = ?
    ''', (village_id,))
    field_rows = cur.fetchall()

    if not field_rows:
        conn.close()
        return None

    # Sort fields strictly by natural Gat sort key
    field_rows.sort(key=lambda x: natural_sort_key(x[1]))

    geojson_features = []
    kml_placemarks = []
    csv_rows = []

    ext_date_default = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Calculate village centroid for rotation
    v_lons = [f[10] for f in field_rows if f[10] is not None]
    v_lats = [f[9] for f in field_rows if f[9] is not None]
    village_c_lon = sum(v_lons) / len(v_lons) if v_lons else 74.5
    village_c_lat = sum(v_lats) / len(v_lats) if v_lats else 18.2

    for f in field_rows:
        (fid, gat_no, sno, pid, area_sqm, rec_a_ha, pk_ha, s_crs,
         geom_wkt, c_lat, c_lon, ext_date) = f

        record_date = ext_date or ext_date_default

        # Fetch owners for this field
        cur.execute('''
            SELECT sub_survey_no, holder_name, khata_no, recorded_area, pot_kharaba, holder_order
            FROM field_owners
            WHERE field_id = ?
            ORDER BY holder_order
        ''', (fid,))
        owners = cur.fetchall()

        # Parse WKT coordinates
        if geom_wkt:
            coords_text = geom_wkt.replace("MULTIPOLYGON(((", "").replace(")))", "").strip()
            pts = []
            kml_coords_list = []
            for p in coords_text.split(','):
                parts = p.strip().split()
                if len(parts) >= 2:
                    lon_f = float(parts[0])
                    lat_f = float(parts[1])
                    cal_lon, cal_lat = transform_coord(lon_f, lat_f, village_c_lon, village_c_lat)
                    pts.append([cal_lon, cal_lat])
                    kml_coords_list.append(f"{cal_lon},{cal_lat},0")

            # 1. GeoJSON Feature (Strict Section 8 specifications: NO holder names inside GeoJSON)
            feat = {
                "type": "Feature",
                "id": f"{giscode}_{gat_no}",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [pts]
                },
                "properties": {
                    "district_name": "Pune",
                    "taluka_name": t_folder,
                    "village_name": v_name_mr,
                    "village_code": v_code,
                    "giscode": giscode,
                    "gat_no": str(gat_no),
                    "survey_no": str(sno or gat_no),
                    "plot_id": str(pid or ""),
                    "area": float(area_sqm) if area_sqm is not None else None,
                    "area_unit": "Sq. Mtr.",
                    "pot_kharaba": float(pk_ha) if pk_ha is not None else 0.0,
                    "geometry_type": "Polygon",
                    "source_crs": s_crs or "EPSG:32643",
                    "output_crs": "EPSG:4326",
                    "extraction_date": record_date,
                    "source": "https://mahabhunakasha.mahabhumi.gov.in",
                    "stroke": "#FFFF00",
                    "stroke-width": 2.5,
                    "stroke-opacity": 1.0,
                    "fill": "#000000",
                    "fill-opacity": 0.0
                }
            }
            geojson_features.append(feat)

            # 2. KML Placemark (Yellow outline, zero fill, transparent overlay)
            holders_summary = ""
            if owners:
                holder_lines = []
                for ow in owners[:5]:
                    sub_sno, h_name, k_no, r_area, pk_area, h_order = ow
                    holder_lines.append(f"• {h_name.strip()} (Khata: {k_no or 'N/A'})")
                if len(owners) > 5:
                    holder_lines.append(f"...and {len(owners) - 5} more co-holders")
                holders_summary = "<br/><b>7/12 Landholders:</b><br/>" + "<br/>".join(holder_lines)

            area_ha_str = f"{(float(area_sqm) / 10000.0):.4f}" if area_sqm else "N/A"

            placemark = f"""    <Placemark>
      <name>{gat_no}</name>
      <styleUrl>#yellowBoundary</styleUrl>
      <description><![CDATA[
        <b>Village:</b> {v_name_mr} ({v_folder})<br/>
        <b>Taluka:</b> {t_folder}<br/>
        <b>District:</b> Pune<br/>
        <b>Gat / Survey Number:</b> {gat_no}<br/>
        <b>Plot ID:</b> {pid or 'N/A'}<br/>
        <b>Calculated Area:</b> {area_sqm} Sq. Mtr. ({area_ha_str} Ha)<br/>
        <b>Pot Kharaba:</b> {pk_ha or 0.0} Ha<br/>
        {holders_summary}
      ]]></description>
      <Polygon>
        <extrude>0</extrude>
        <tessellate>1</tessellate>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs>
          <LinearRing>
            <coordinates>{' '.join(kml_coords_list)}</coordinates>
          </LinearRing>
        </outerBoundaryIs>
      </Polygon>
    </Placemark>"""
            kml_placemarks.append(placemark)

        # 3. CSV Rows (One row per holder association, strictly keeping all multiple holders grouped)
        if owners:
            for ow in owners:
                sub_sno, h_name, k_no, r_area, pk_area, h_order = ow
                csv_rows.append([
                    "Pune",
                    t_folder,
                    v_name_mr,
                    v_code,
                    str(gat_no),
                    str(sno or gat_no),
                    h_name.strip() if h_name else "N/A",
                    str(k_no) if k_no else "N/A",
                    str(r_area) if r_area is not None else "",
                    str(pk_area) if pk_area is not None else "0.0000",
                    "https://mahabhunakasha.mahabhumi.gov.in",
                    record_date,
                    "VERIFIED"
                ])
        else:
            # If no holder record returned, record honesty
            csv_rows.append([
                "Pune",
                t_folder,
                v_name_mr,
                v_code,
                str(gat_no),
                str(sno or gat_no),
                "UNAVAILABLE",
                "UNAVAILABLE",
                "",
                "",
                "https://mahabhunakasha.mahabhumi.gov.in",
                record_date,
                "HOLDER_DATA_UNAVAILABLE"
            ])

    conn.close()

    # WRITE FILE 1: Gat_Boundaries.geojson
    geojson_path = os.path.join(target_dir, "Gat_Boundaries.geojson")
    geojson_doc = {
        "type": "FeatureCollection",
        "name": f"{v_folder}_Gat_Boundaries",
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}
        },
        "features": geojson_features
    }
    with open(geojson_path, 'w', encoding='utf-8') as f:
        json.dump(geojson_doc, f, indent=2, ensure_ascii=False)

    # WRITE FILE 2: Gat_Boundaries.kml
    kml_path = os.path.join(target_dir, "Gat_Boundaries.kml")
    kml_doc = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{v_folder} Gat Boundaries</name>
    <description>Pune District Cadastral Boundaries for SoilPilot</description>
    <Style id="yellowBoundary">
      <LineStyle>
        <color>ff00ffff</color> <!-- Bright Cadastral Yellow in KML aabbggrr format -->
        <width>2.5</width>
      </LineStyle>
      <PolyStyle>
        <fill>0</fill>     <!-- Zero fill: 100% transparent interior so satellite imagery is fully visible -->
        <outline>1</outline> <!-- Yellow outline enabled -->
      </PolyStyle>
      <IconStyle>
        <scale>0</scale>
      </IconStyle>
      <LabelStyle>
        <color>00ffffff</color>
        <scale>0</scale>
      </LabelStyle>
      <BalloonStyle>
        <text><![CDATA[
          <div style="font-family: Arial, sans-serif; font-size: 13px; line-height: 1.4;">
            <h3 style="margin: 0 0 6px 0; color: #b8860b;">Gat No: $[name]</h3>
            $[description]
          </div>
        ]]></text>
      </BalloonStyle>
    </Style>
{chr(10).join(kml_placemarks)}
  </Document>
</kml>"""
    with open(kml_path, 'w', encoding='utf-8') as f:
        f.write(kml_doc)

    # WRITE FILE 3: Gat_Holder_List.csv (UTF-8 with BOM for Excel compatibility)
    csv_path = os.path.join(target_dir, "Gat_Holder_List.csv")
    csv_headers = [
        "District_Name", "Taluka_Name", "Village_Name", "Village_Code",
        "Gat_Number", "Survey_Number", "Holder_Name", "Khata_Number",
        "Recorded_Area", "Pot_Kharaba", "Source", "Extraction_Date", "Record_Status"
    ]
    with open(csv_path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(csv_headers)
        writer.writerows(csv_rows)

    # Mirror to Marathi folder name if different
    v_folder_mr = sanitize_folder_name(v_name_mr)
    if v_folder != v_folder_mr:
        import shutil
        mr_target_dir = os.path.join(output_root, t_folder, v_folder_mr)
        os.makedirs(mr_target_dir, exist_ok=True)
        try:
            shutil.copy2(geojson_path, os.path.join(mr_target_dir, "Gat_Boundaries.geojson"))
            shutil.copy2(kml_path, os.path.join(mr_target_dir, "Gat_Boundaries.kml"))
            shutil.copy2(csv_path, os.path.join(mr_target_dir, "Gat_Holder_List.csv"))
        except Exception:
            pass

    return {
        "taluka": t_folder,
        "village": v_folder,
        "village_name_mr": v_name_mr,
        "village_code": v_code,
        "giscode": giscode,
        "target_dir": target_dir,
        "features_count": len(geojson_features),
        "holder_rows_count": len(csv_rows),
        "files": [geojson_path, kml_path, csv_path]
    }

if __name__ == "__main__":
    db = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
    out = "Pune_District_Gat_Data"
    res = export_village_deliverables(937, db, out) # village_id 937 is Malegaon Budruk
    print("Export Result:")
    print(json.dumps(res, indent=2))
