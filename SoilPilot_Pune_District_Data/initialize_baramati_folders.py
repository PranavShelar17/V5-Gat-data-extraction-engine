import os
import sqlite3
from baramati_village_mapping import get_baramati_folder_name

db_path = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()

cur.execute('''
    SELECT v.village_id, v.village_name, v.village_code, v.giscode
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
    WHERE t.taluka_code = '13'
''')

villages = cur.fetchall()
conn.close()

baramati_root = "Pune_District_Gat_Data/Baramati"
os.makedirs(baramati_root, exist_ok=True)

created_dirs = []
for vid, vname, vcode, gisc in villages:
    folder_name = get_baramati_folder_name(vcode, vname)
    v_path = os.path.join(baramati_root, folder_name)
    os.makedirs(v_path, exist_ok=True)
    created_dirs.append(v_path)

print(f"Created all {len(created_dirs)} village folders under {baramati_root}")
print("Sample first 10 folders:")
for d in created_dirs[:10]:
    print(" ", os.path.basename(d))
