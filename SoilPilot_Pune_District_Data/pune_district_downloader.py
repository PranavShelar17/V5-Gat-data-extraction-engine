"""
SoilPilot – Pune District Full Cadastral Downloader & GIS Engine
Sequentially processes all talukas and villages in Pune District, Maharashtra.
Automatically detects completed villages, skips extracted plots, transforms
coordinates to EPSG:4326 via pure-Python Bowring geodesy, and exports:
    Pune_District_Gat_Data/{Taluka}/{Village}/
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
import argparse
from datetime import datetime
import urllib3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extraction_engine import BhuNakshaExtractor, GeodeticTransformer
from scratch.build_pune_district_structure import export_village_deliverables, TALUKA_NAME_MAP, sanitize_folder_name

urllib3.disable_warnings()

log_dir = "SoilPilot_Pune_District_Data/09_Extraction_Logs"
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "pune_district_extraction.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("PuneDistrictDownloader")

def natural_sort_key(s):
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r'(\d+)', str(s).strip())]

def process_taluka(taluka_code: str, extractor: BhuNakshaExtractor, output_root="Pune_District_Gat_Data"):
    db_path = extractor.db_path
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute('''
        SELECT t.taluka_id, t.taluka_name, t.taluka_code
        FROM talukas t
        WHERE t.taluka_code = ?
    ''', (str(taluka_code).zfill(2),))
    t_row = cur.fetchone()
    if not t_row:
        logger.error(f"Taluka code {taluka_code} not found in database!")
        conn.close()
        return

    tid, tname_mr, tcode = t_row
    t_folder_en, _ = TALUKA_NAME_MAP.get(tcode, (sanitize_folder_name(tname_mr), tname_mr))

    cur.execute('''
        SELECT v.village_id, v.village_name, v.village_code, v.giscode
        FROM villages v
        WHERE v.taluka_id = ?
        ORDER BY CAST(v.village_code AS INTEGER)
    ''', (tid,))
    villages = cur.fetchall()

    logger.info(f"\n=======================================================")
    logger.info(f"STARTING TALUKA: {t_folder_en} ({tname_mr}, Code {tcode}) - {len(villages)} Villages")
    logger.info(f"=======================================================")

    taluka_dir = os.path.join(output_root, t_folder_en)
    os.makedirs(taluka_dir, exist_ok=True)

    for idx, (vid, vname, vcode, gisc) in enumerate(villages, start=1):
        v_folder_clean = sanitize_folder_name(vname)
        target_dir = os.path.join(taluka_dir, v_folder_clean)
        os.makedirs(target_dir, exist_ok=True)

        geojson_f = os.path.join(target_dir, "Gat_Boundaries.geojson")
        kml_f = os.path.join(target_dir, "Gat_Boundaries.kml")
        csv_f = os.path.join(target_dir, "Gat_Holder_List.csv")

        # Check if already complete
        if os.path.exists(geojson_f) and os.path.exists(kml_f) and os.path.exists(csv_f):
            if os.path.getsize(geojson_f) > 500 and os.path.getsize(csv_f) > 100:
                logger.info(f"[{idx}/{len(villages)}] {t_folder_en}/{v_folder_clean} already completed. Skipping.")
                continue

        logger.info(f"\n-------------------------------------------------------")
        logger.info(f"[{idx}/{len(villages)}] Processing: {t_folder_en}/{vname} ({v_folder_clean}) | GIS: {gisc}")
        logger.info(f"-------------------------------------------------------")

        # Check existing plots in DB
        cur.execute("SELECT gat_no FROM fields WHERE village_id = ?", (vid,))
        existing_gats = set(str(r[0]) for r in cur.fetchall())

        # Fetch plot registry from portal
        plots = extractor.get_village_plot_list(gisc)
        if not plots:
            logger.warning(f"No plot numbers returned for {v_folder_clean} ({gisc}). Marking DATA_UNAVAILABLE.")
            cur.execute("UPDATE village_extraction_progress SET processing_status = 'DATA_UNAVAILABLE' WHERE village_id = ?", (vid,))
            conn.commit()
            continue

        remaining_plots = [p for p in plots if str(p) not in existing_gats]
        logger.info(f"Total plots in registry: {len(plots)} (Already in DB: {len(existing_gats)}, Remaining: {len(remaining_plots)})")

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
                logger.info(f"   [{p_idx}/{len(remaining_plots)}] plots extracted for {v_folder_clean}...")

        # Export village files now that all plots are in DB
        export_res = export_village_deliverables(vid, db_path, output_root)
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
            ''', (len(plots), len(plots), len(plots), export_res['holder_rows_count'], datetime.now().isoformat(), vid))
            conn.commit()
            logger.info(f"SUCCESS: Village {t_folder_en}/{v_folder_clean} COMPLETED & DELIVERED ({len(plots)} Gats, {export_res['holder_rows_count']} holders).")

    conn.close()
    logger.info(f"\nTALUKA {t_folder_en} COMPLETE!")

def run_downloader(selected_talukas=None, delay=0.30):
    extractor = BhuNakshaExtractor(request_delay=delay)
    
    # Priority order of talukas in Pune district
    priority_talukas = ['14', '09', '10', '03', '07', '02', '01', '04', '05', '06', '11', '12']

    if selected_talukas:
        target_list = [str(t).zfill(2) for t in selected_talukas]
    else:
        target_list = priority_talukas

    logger.info(f"Initiating extraction for talukas: {target_list}")
    for tcode in target_list:
        process_taluka(tcode, extractor)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pune District Cadastral Downloader")
    parser.add_argument("--taluka", nargs="*", help="Specific taluka codes to process (e.g. 14 for Indapur)")
    parser.add_argument("--delay", type=float, default=0.30, help="Request delay in seconds")
    args = parser.parse_args()

    run_downloader(selected_talukas=args.taluka, delay=args.delay)
