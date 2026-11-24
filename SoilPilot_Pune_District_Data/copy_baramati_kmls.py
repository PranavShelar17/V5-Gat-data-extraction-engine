import os
import shutil
import sqlite3
from baramati_village_mapping import BARAMATI_VILLAGE_NAMES

db_path = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
source_base = r'Pune_District_Gat_Data/Baramati'
target_dir = r'c:\Users\Admin\Desktop\gat data\kml of baramati'

os.makedirs(target_dir, exist_ok=True)

conn = sqlite3.connect(db_path)
c = conn.cursor()
c.execute('''
    SELECT v.village_name, v.village_code 
    FROM villages v 
    JOIN talukas t ON v.taluka_id = t.taluka_id 
    WHERE t.taluka_code = '13'
    ORDER BY v.village_name
''')
villages = c.fetchall()
conn.close()

copied_count = 0
missing_count = 0
verified_yellow_count = 0

print(f"Copying KML files for all {len(villages)} Baramati villages into '{target_dir}'...")

for vname_mr, vcode in villages:
    en_name = BARAMATI_VILLAGE_NAMES.get(str(vcode), vname_mr)
    
    src_kml = os.path.join(source_base, en_name, "Gat_Boundaries.kml")
    dst_kml = os.path.join(target_dir, f"{en_name}.kml")
    
    # If not found in English dir, try Marathi dir
    if not os.path.exists(src_kml):
        mr_clean = vname_mr.strip().replace(' ', '_')
        alt_src = os.path.join(source_base, mr_clean, "Gat_Boundaries.kml")
        if os.path.exists(alt_src):
            src_kml = alt_src

    if os.path.exists(src_kml) and os.path.getsize(src_kml) > 100:
        shutil.copy2(src_kml, dst_kml)
        copied_count += 1
        
        # Verify yellow style
        with open(dst_kml, 'r', encoding='utf-8') as f:
            txt = f.read(1500)
            if 'yellowBoundary' in txt and '<fill>0</fill>' in txt:
                verified_yellow_count += 1
    else:
        print(f"WARNING: Missing or empty KML for {en_name} ({vname_mr}) at {src_kml}")
        missing_count += 1

print(f"\nRESULTS:")
print(f"Total Villages: {len(villages)}")
print(f"KML Files Successfully Copied: {copied_count}")
print(f"Verified Yellow Boundary Styling: {verified_yellow_count} / {copied_count}")
print(f"Missing: {missing_count}")

# Check files in target
target_files = os.listdir(target_dir)
print(f"\nTotal files in '{target_dir}': {len(target_files)}")
print("Sample files:")
for f in sorted(target_files)[:15]:
    sz_kb = os.path.getsize(os.path.join(target_dir, f)) / 1024
    print(f"  📄 {f} ({sz_kb:.1f} KB)")
