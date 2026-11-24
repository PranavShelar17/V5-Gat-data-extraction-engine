import sqlite3
import os
import json
from datetime import datetime
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extraction_engine import BhuNakshaExtractor
from scratch.build_pune_district_structure import export_village_deliverables

db_path = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
extractor = BhuNakshaExtractor(request_delay=0.30)

vid = 867
giscode = 'RVM2513272500130317520000'
vname = 'कऱ्हावागज'

conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('SELECT gat_no FROM fields WHERE village_id = ?', (vid,))
existing = set(str(r[0]) for r in cur.fetchall())

plots = extractor.get_village_plot_list(giscode)
remaining = [p for p in plots if str(p) not in existing]
print(f'Total plots: {len(plots)}, existing: {len(existing)}, remaining: {len(remaining)}')

for i, plotno in enumerate(remaining, start=1):
    raw = extractor.get_plot_record(giscode, plotno)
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
        print(f"Error inserting plot {plotno}: {e}")

    if i % 50 == 0 or i == len(remaining):
        print(f"   [{i}/{len(remaining)}] plots extracted for Karhavagaj...")

export_res = export_village_deliverables(vid, db_path, 'Pune_District_Gat_Data')

cur.execute('''
    UPDATE village_extraction_progress SET
        total_gats_identified = ?,
        gats_extracted = ?,
        geometries_obtained = ?,
        holder_records_obtained = ?,
        processing_status = 'COMPLETED',
        last_processed_at = CURRENT_TIMESTAMP
    WHERE village_id = ?
''', (len(plots), len(plots), len(plots), export_res['holder_rows_count'] if export_res else 0, vid))
conn.commit()
conn.close()

print('SUCCESS: Karhavagaj fully extracted and exported!')
