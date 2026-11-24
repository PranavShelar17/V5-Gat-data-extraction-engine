"""
SoilPilot – Cadastral Deliverables Yellow Styling Regeneration
Regenerates all KML and GeoJSON deliverable files for all completed villages
in Baramati Taluka with bright yellow outlines, zero fill (<fill>0</fill>),
clamped to ground, and rich balloon popups matching Photo 2.
"""

import os
import sys
import sqlite3
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scratch.build_pune_district_structure import export_village_deliverables

db_path = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
output_root = "Pune_District_Gat_Data"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

cur.execute("""
    SELECT v.village_id, v.village_name, v.village_code, t.taluka_name, t.taluka_code
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
    JOIN village_extraction_progress p ON v.village_id = p.village_id
    WHERE p.processing_status = 'COMPLETED'
    ORDER BY t.taluka_id, CAST(v.village_code AS INTEGER)
""")
completed_villages = cur.fetchall()
conn.close()

print(f"Regenerating KML & GeoJSON with Yellow Boundary styling for {len(completed_villages)} villages...")

start_time = time.time()
updated_count = 0

for idx, (vid, vname_mr, vcode, tname_mr, tcode) in enumerate(completed_villages, start=1):
    res = export_village_deliverables(vid, db_path, output_root)
    if res:
        updated_count += 1
        if idx % 15 == 0 or idx == len(completed_villages):
            print(f"[{idx}/{len(completed_villages)}] Updated: {res['taluka']}/{res['village']} ({res['features_count']} Gats)")

elapsed = time.time() - start_time
print(f"\nSUCCESS: Successfully updated {updated_count} villages in {elapsed:.1f} seconds!")
