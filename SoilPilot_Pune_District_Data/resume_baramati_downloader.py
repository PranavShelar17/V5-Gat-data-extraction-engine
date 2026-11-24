"""
SoilPilot – High-Efficiency Resumable Baramati Taluka Downloader
Handles seamless restart recovery, database sync, and real-time deliverable export.
Outputs:
Pune_District_Gat_Data/Baramati/{Village_Name}/
    ├── Gat_Boundaries.geojson
    ├── Gat_Boundaries.kml
    └── Gat_Holder_List.csv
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
from scratch.build_pune_district_structure import export_village_deliverables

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
logger = logging.getLogger("BaramatiResumableDownloader")

def natural_sort_key(s):
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s).strip())]

def sync_completed_villages_from_db(db_path, output_root="Pune_District_Gat_Data"):
    """
    Checks all villages in DB that already have fields and ensures their
    3 files exist and are up to date.
    """
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute('''
        SELECT v.village_id, v.village_name, v.village_code, v.giscode, COUNT(f.field_id)
        FROM villages v
        JOIN fields f ON v.village_id = f.village_id
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13'
        GROUP BY v.village_id
    ''')
    completed_in_db = cur.fetchall()
    conn.close()

    for vid, vname, vcode, gisc, f_cnt in completed_in_db:
        folder_name = get_baramati_folder_name(vcode, vname)
        target_dir = os.path.join(output_root, "Baramati", folder_name)
        geojson_f = os.path.join(target_dir, "Gat_Boundaries.geojson")
        kml_f = os.path.join(target_dir, "Gat_Boundaries.kml")
        csv_f = os.path.join(target_dir, "Gat_Holder_List.csv")

        if not (os.path.exists(geojson_f) and os.path.exists(kml_f) and os.path.exists(csv_f)):
            logger.info(f"Syncing DB records for {folder_name} ({f_cnt} fields) to files...")
            export_village_deliverables(vid, db_path, output_root)
            logger.info(f"Successfully generated files for {folder_name} from DB cache.")

def run_resumable_downloader(delay=0.30):
    extractor = BhuNakshaExtractor(request_delay=delay)
    db_path = extractor.db_path
    
    # 1. Sync any DB-cached villages first (e.g. Dandwadi)
    sync_completed_villages_from_db(db_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute('''
        SELECT v.village_id, v.village_name, v.village_code, v.giscode
        FROM villages v
        JOIN talukas t ON v.taluka_id = t.taluka_id
        WHERE t.taluka_code = '13'
        ORDER BY CAST(v.village_code AS INTEGER)
    ''')
    villages = cur.fetchall()

    logger.info(f"Loaded {len(villages)} total villages for Baramati Taluka.")

    baramati_root = "Pune_District_Gat_Data/Baramati"
    os.makedirs(baramati_root, exist_ok=True)

    completed_count = 0

    for idx, (vid, vname, vcode, gisc) in enumerate(villages, start=1):
        folder_name = get_baramati_folder_name(vcode, vname)
        target_dir = os.path.join(baramati_root, folder_name)
        os.makedirs(target_dir, exist_ok=True)

        geojson_f = os.path.join(target_dir, "Gat_Boundaries.geojson")
        kml_f = os.path.join(target_dir, "Gat_Boundaries.kml")
        csv_f = os.path.join(target_dir, "Gat_Holder_List.csv")

        # If files exist and have valid size, skip
        if os.path.exists(geojson_f) and os.path.exists(kml_f) and os.path.exists(csv_f):
            if os.path.getsize(geojson_f) > 500 and os.path.getsize(csv_f) > 100:
                logger.info(f"[{idx}/{len(villages)}] {folder_name} already completed. Skipping.")
                continue

        logger.info(f"\n=======================================================")
        logger.info(f"[{idx}/{len(villages)}] Processing: {vname} ({folder_name}) | GIS: {gisc}")
        logger.info(f"=======================================================")

        # Check existing plots in DB for this village
        cur.execute("SELECT gat_no FROM fields WHERE village_id = ?", (vid,))
        existing_gats = set(str(r[0]) for r in cur.fetchall())

        # Fetch plot list from portal
        plots = extractor.get_village_plot_list(gisc)
        if not plots:
            logger.warning(f"No plot numbers returned for {folder_name} ({gisc}). Marking DATA_UNAVAILABLE.")
            cur.execute("UPDATE village_extraction_progress SET processing_status = 'DATA_UNAVAILABLE' WHERE village_id = ?", (vid,))
            conn.commit()
            continue

        logger.info(f"Total plots in registry: {len(plots)} (Already extracted: {len(existing_gats)})")

        remaining_plots = [p for p in plots if str(p) not in existing_gats]
        logger.info(f"Remaining plots to download: {len(remaining_plots)}")

        for p_idx, plotno in enumerate(remaining_plots, start=1):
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
                logger.error(f"DB insert error for plot {plotno}: {e}")
                conn.rollback()

            if p_idx % 25 == 0 or p_idx == len(remaining_plots):
                logger.info(f"   [{p_idx}/{len(remaining_plots)}] plots extracted for {folder_name}...")

        # Export village files now that all plots are in DB
        export_res = export_village_deliverables(vid, db_path, "Pune_District_Gat_Data")
        if export_res:
            cur.execute('''
                UPDATE village_extraction_progress SET
                    total_gats_identified = ?,
                    gats_extracted = ?,
                    geometries_obtained = ?,
                    holder_records_obtained = ?,
                    processing_status = 'COMPLETED',
                    last_processed_at = ?
                WHERE village_id = ?
            ''', (len(plots), export_res['features_count'], export_res['features_count'], export_res['holder_rows_count'], datetime.now().isoformat(), vid))
            conn.commit()
            completed_count += 1
            logger.info(f"SUCCESS: Village {folder_name} COMPLETED & DELIVERED ({export_res['features_count']} Gats, {export_res['holder_rows_count']} holders).")

    conn.close()
    logger.info(f"Batch run completed. Total new villages processed: {completed_count}")

if __name__ == "__main__":
    run_resumable_downloader()
