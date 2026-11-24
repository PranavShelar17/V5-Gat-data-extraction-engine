"""
SoilPilot – Baramati Taluka Cadastral Extraction & Downloader
Processes all villages of Baramati Taluka, extracting:
- Gat_Boundaries.geojson
- Gat_Boundaries.kml
- Gat_Holder_List.csv
"""

import os
import sys
import time
import json
import csv
import re
import sqlite3
import logging
from datetime import datetime
import requests
import urllib3

from extraction_engine import BhuNakshaExtractor, GeodeticTransformer
from baramati_village_mapping import get_baramati_folder_name

urllib3.disable_warnings()

log_file = "SoilPilot_Pune_District_Data/09_Extraction_Logs/baramati_taluka_extraction.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("BaramatiDownloader")

def natural_sort_key(s):
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s).strip())]

def export_village_files(target_dir, v_info, fields_data):
    """
    Saves Gat_Boundaries.geojson, Gat_Boundaries.kml, and Gat_Holder_List.csv
    strictly sorted in natural numerical Gat sequence.
    """
    # Sort fields by natural Gat order
    fields_data.sort(key=lambda x: natural_sort_key(x['gat_no']))

    geojson_features = []
    kml_placemarks = []
    csv_rows = []

    ext_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for f in fields_data:
        gat_no = f['gat_no']
        area_sqm = f['area_sqm']
        pk_ha = f['pot_kharaba_ha']
        rings_wgs84 = f['rings_wgs84']
        owners = f['owners']
        pid = f.get('plot_id', '')

        # 1. GeoJSON Feature
        if rings_wgs84:
            feat = {
                "type": "Feature",
                "id": f"{v_info['giscode']}_{gat_no}",
                "geometry": {
                    "type": "MultiPolygon" if len(rings_wgs84) > 1 else "Polygon",
                    "coordinates": [rings_wgs84] if len(rings_wgs84) > 1 else rings_wgs84
                },
                "properties": {
                    "district_name": "Pune",
                    "taluka_name": "Baramati",
                    "village_name": v_info['village_name'],
                    "village_code": v_info['village_code'],
                    "giscode": v_info['giscode'],
                    "gat_no": str(gat_no),
                    "survey_no": str(gat_no),
                    "plot_id": str(pid),
                    "area": float(area_sqm) if area_sqm is not None else None,
                    "area_unit": "Sq. Mtr.",
                    "pot_kharaba": float(pk_ha) if pk_ha is not None else 0.0,
                    "geometry_type": "MultiPolygon" if len(rings_wgs84) > 1 else "Polygon",
                    "source_crs": "EPSG:32643",
                    "output_crs": "EPSG:4326",
                    "extraction_date": ext_date,
                    "source": "https://mahabhunakasha.mahabhumi.gov.in"
                }
            }
            geojson_features.append(feat)

            # 2. KML Placemark
            kml_coords = []
            for ring in rings_wgs84:
                kml_coords.append(' '.join(f"{pt[0]},{pt[1]},0" for pt in ring))
            outer_ring = kml_coords[0] if kml_coords else ""

            placemark = f"""    <Placemark>
      <name>{gat_no}</name>
      <description><![CDATA[<b>Gat Number:</b> {gat_no}<br/><b>Village:</b> {v_info['village_name']}<br/><b>Taluka:</b> Baramati<br/><b>Area:</b> {area_sqm} Sq. Mtr.]]></description>
      <Polygon>
        <extrude>1</extrude>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs><LinearRing><coordinates>{outer_ring}</coordinates></LinearRing></outerBoundaryIs>
      </Polygon>
    </Placemark>"""
            kml_placemarks.append(placemark)

        # 3. CSV Rows (Preserve all holders, grouped under each Gat)
        if owners:
            for ow in owners:
                csv_rows.append([
                    "Pune",
                    "Baramati",
                    v_info['village_name'],
                    v_info['village_code'],
                    str(gat_no),
                    str(gat_no),
                    ow.get('holder_name', 'N/A'),
                    str(ow.get('khata_no', 'N/A')),
                    str(ow.get('recorded_area', '')),
                    str(ow.get('pot_kharaba', '0.0000')),
                    "https://mahabhunakasha.mahabhumi.gov.in",
                    ext_date,
                    "VERIFIED"
                ])
        else:
            csv_rows.append([
                "Pune",
                "Baramati",
                v_info['village_name'],
                v_info['village_code'],
                str(gat_no),
                str(gat_no),
                "UNAVAILABLE",
                "UNAVAILABLE",
                "",
                "",
                "https://mahabhunakasha.mahabhumi.gov.in",
                ext_date,
                "HOLDER_DATA_UNAVAILABLE"
            ])

    # Save GeoJSON
    geojson_path = os.path.join(target_dir, "Gat_Boundaries.geojson")
    with open(geojson_path, 'w', encoding='utf-8') as gf:
        json.dump({
            "type": "FeatureCollection",
            "name": f"{v_info['folder_name']}_Gat_Boundaries",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": geojson_features
        }, gf, indent=2, ensure_ascii=False)

    # Save KML
    kml_path = os.path.join(target_dir, "Gat_Boundaries.kml")
    with open(kml_path, 'w', encoding='utf-8') as kf:
        kf.write(f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{v_info['folder_name']} Gat Boundaries</name>
{chr(10).join(kml_placemarks)}
  </Document>
</kml>""")

    # Save CSV
    csv_path = os.path.join(target_dir, "Gat_Holder_List.csv")
    csv_headers = [
        "District_Name", "Taluka_Name", "Village_Name", "Village_Code",
        "Gat_Number", "Survey_Number", "Holder_Name", "Khata_Number",
        "Recorded_Area", "Pot_Kharaba", "Source", "Extraction_Date", "Record_Status"
    ]
    with open(csv_path, 'w', encoding='utf-8-sig', newline='') as cf:
        writer = csv.writer(cf)
        writer.writerow(csv_headers)
        writer.writerows(csv_rows)

    logger.info(f"Delivered {len(geojson_features)} boundaries and {len(csv_rows)} holder rows to {target_dir}")
    return len(geojson_features), len(csv_rows)


def run_baramati_taluka_downloader(max_villages=None, delay=0.35):
    extractor = BhuNakshaExtractor(request_delay=delay)
    db_path = extractor.db_path
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Query all 117 Baramati villages
    cur.execute('''
        SELECT v.village_id, v.village_name, v.village_code, v.giscode
        FROM villages v
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13'
        ORDER BY CAST(v.village_code AS INTEGER)
    ''')
    villages = cur.fetchall()

    logger.info(f"Loaded {len(villages)} villages for Baramati Taluka.")

    baramati_root = "Pune_District_Gat_Data/Baramati"
    os.makedirs(baramati_root, exist_ok=True)

    completed_in_run = 0

    for idx, (vid, vname, vcode, gisc) in enumerate(villages, start=1):
        if max_villages and completed_in_run >= max_villages:
            logger.info(f"Reached batch limit of {max_villages} villages for this run.")
            break

        folder_name = get_baramati_folder_name(vcode, vname)
        target_dir = os.path.join(baramati_root, folder_name)
        os.makedirs(target_dir, exist_ok=True)

        v_info = {
            "village_id": vid,
            "village_name": vname,
            "village_code": vcode,
            "giscode": gisc,
            "folder_name": folder_name
        }

        # Check if already completed
        geojson_f = os.path.join(target_dir, "Gat_Boundaries.geojson")
        kml_f = os.path.join(target_dir, "Gat_Boundaries.kml")
        csv_f = os.path.join(target_dir, "Gat_Holder_List.csv")

        if os.path.exists(geojson_f) and os.path.exists(kml_f) and os.path.exists(csv_f):
            if os.path.getsize(geojson_f) > 500 and os.path.getsize(csv_f) > 100:
                logger.info(f"[{idx}/{len(villages)}] {folder_name} already completed. Skipping.")
                continue

        logger.info(f"\n[{idx}/{len(villages)}] Processing Village: {vname} ({folder_name}) | GIS: {gisc}")

        # Fetch plot list
        plots = extractor.get_village_plot_list(gisc)
        if not plots:
            logger.warning(f"No plot numbers returned for {folder_name} ({gisc}). Checking status.")
            cur.execute("UPDATE village_extraction_progress SET processing_status = 'DATA_UNAVAILABLE' WHERE village_id = ?", (vid,))
            conn.commit()
            continue

        logger.info(f"Found {len(plots)} plots for {folder_name}.")

        fields_data = []

        for p_idx, plotno in enumerate(plots, start=1):
            raw = extractor.get_plot_record(gisc, plotno)
            if not raw or not raw.get('the_geom'):
                continue

            rings_utm = extractor.parse_wkt_geometry(raw.get('the_geom'))
            calc_area, c_lat, c_lon, bbox, rings_wgs84 = extractor.compute_polygon_metrics(rings_utm)
            holders = extractor.parse_landholders(raw.get('info', ''))
            is_valid = len(rings_utm) > 0 and len(rings_utm[0]) >= 4 and rings_utm[0][0] == rings_utm[0][-1]

            wkt_wgs84 = f"MULTIPOLYGON((({','.join(f'{pt[0]} {pt[1]}' for pt in rings_wgs84[0])})))" if rings_wgs84 else None
            bbox_str = json.dumps([round(b, 7) for b in bbox])

            # Store in DB
            try:
                cur.execute('''
                    INSERT OR REPLACE INTO fields (
                        village_id, gat_no, survey_no, plot_id, area_sqm,
                        recorded_area_ha, pot_kharaba_ha, source_crs,
                        geometry_wkt_wgs84, centroid_lat, centroid_lon,
                        bbox_wgs84, is_valid_geom, extraction_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    vid, str(plotno), str(plotno), raw.get('plotid'),
                    raw.get('area'),
                    holders[0].get('recorded_area') if holders else None,
                    holders[0].get('pot_kharaba') if holders else None,
                    'EPSG:32643', wkt_wgs84,
                    round(c_lat, 7) if c_lat else None,
                    round(c_lon, 7) if c_lon else None,
                    bbox_str, 1 if is_valid else 0,
                    datetime.now().isoformat()
                ))
                field_id = cur.lastrowid

                cur.execute("DELETE FROM field_owners WHERE field_id = ?", (field_id,))
                for o_idx, h in enumerate(holders, start=1):
                    cur.execute('''
                        INSERT INTO field_owners (
                            field_id, sub_survey_no, holder_name, khata_no,
                            recorded_area, pot_kharaba, holder_order, extraction_date
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        field_id, h.get('sub_survey_no'), h.get('holder_name'),
                        str(h.get('khata_no')), h.get('recorded_area'),
                        h.get('pot_kharaba'), o_idx, datetime.now().isoformat()
                    ))
                conn.commit()
            except Exception as e:
                logger.error(f"DB Error for plot {plotno}: {e}")
                conn.rollback()

            fields_data.append({
                'gat_no': str(plotno),
                'area_sqm': raw.get('area'),
                'pot_kharaba_ha': holders[0].get('pot_kharaba') if holders else 0.0,
                'rings_wgs84': rings_wgs84,
                'plot_id': raw.get('plotid'),
                'owners': holders
            })

            if p_idx % 25 == 0 or p_idx == len(plots):
                logger.info(f"   [{p_idx}/{len(plots)}] plots extracted for {folder_name}...")

        # Export village files
        if fields_data:
            g_cnt, h_cnt = export_village_files(target_dir, v_info, fields_data)
            cur.execute('''
                UPDATE village_extraction_progress SET
                    total_gats_identified = ?,
                    gats_extracted = ?,
                    geometries_obtained = ?,
                    holder_records_obtained = ?,
                    processing_status = 'COMPLETED',
                    last_processed_at = ?
                WHERE village_id = ?
            ''', (len(plots), g_cnt, g_cnt, h_cnt, datetime.now().isoformat(), vid))
            conn.commit()
            completed_in_run += 1
            logger.info(f"SUCCESS: Village {folder_name} COMPLETED ({g_cnt} Gats, {h_cnt} holders).")

    conn.close()
    logger.info(f"\nExtraction run finished. Total villages processed: {completed_in_run}")

if __name__ == "__main__":
    run_baramati_taluka_downloader()
