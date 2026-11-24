import sys
import os
import json
import sqlite3
sys.path.append("SoilPilot_Pune_District_Data")
from extraction_engine import BhuNakshaExtractor
from scratch.build_pune_district_structure import export_village_deliverables

giscode = 'RVM2501272500130302160000' # Let's verify exact giscode from DB
db_path = 'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute("SELECT village_id, giscode, village_name FROM villages WHERE village_name = 'अमरापूर'")
v_row = cur.fetchone()
print("Amrapur village row:", v_row)
vid, gisc, vname = v_row
conn.close()

extractor = BhuNakshaExtractor(request_delay=0.35)
plots = extractor.get_village_plot_list(gisc)
print(f"Total plots in {vname}: {len(plots)}")

# Extract all 16 plots
res = extractor.extract_village_sample(gisc, plot_limit=len(plots))
print("Extraction summary:", res)

# Now export to Pune_District_Gat_Data/Junnar/Amrapur/
out = "Pune_District_Gat_Data"
exp_res = export_village_deliverables(vid, db_path, out)
print("Export Deliverables summary:", exp_res)
