import sqlite3
import os

db_path = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# 1. Total Cadastral Metrics
cur.execute('SELECT COUNT(*) FROM fields')
total_fields = cur.fetchone()[0]

cur.execute('SELECT COUNT(*) FROM field_owners')
total_owners = cur.fetchone()[0]

# 2. Taluka Breakdown
cur.execute('''
    SELECT 
        t.taluka_id,
        t.taluka_code,
        t.taluka_name,
        COUNT(v.village_id) AS total_villages,
        SUM(CASE WHEN p.processing_status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_villages,
        SUM(COALESCE(p.gats_extracted, 0)) AS total_gats_extracted,
        SUM(COALESCE(p.holder_records_obtained, 0)) AS total_holders_extracted
    FROM talukas t
    LEFT JOIN villages v ON t.taluka_id = v.taluka_id
    LEFT JOIN village_extraction_progress p ON v.village_id = p.village_id
    GROUP BY t.taluka_id
    ORDER BY t.taluka_id
''')
taluka_rows = cur.fetchall()

print("================================================================================")
print("             SOILPILOT PUNE DISTRICT - END OF DAY STATUS REPORT                ")
print("================================================================================")
print(f"Total Gat Boundaries Extracted & Stored: {total_fields:,}")
print(f"Total Recorded 7/12 Landholders Mapped:   {total_owners:,}")
print("--------------------------------------------------------------------------------")
print(f"{'Taluka Name':<15} | {'Code':<5} | {'Completed / Total':<18} | {'Gats Extracted':<15} | {'Status'}")
print("--------------------------------------------------------------------------------")

for r in taluka_rows:
    tid, tcode, tname, tot_v, comp_v, gats, holders = r
    status = "100% COMPLETE" if comp_v == tot_v and tot_v > 0 else (f"{comp_v} done" if comp_v > 0 else "Pending")
    print(f"{tname:<15} | {tcode:<5} | {comp_v:>3} / {tot_v:<3} villages   | {gats:>10,} gats   | {status}")

print("--------------------------------------------------------------------------------")

# 3. Check Indapur Details specifically
cur.execute('''
    SELECT v.village_name, p.total_gats_identified, p.gats_extracted, p.holder_records_obtained, p.processing_status
    FROM villages v
    JOIN village_extraction_progress p ON v.village_id = p.village_id
    JOIN talukas t ON v.taluka_id = t.taluka_id
    WHERE t.taluka_code = '14' AND p.processing_status = 'COMPLETED'
    ORDER BY p.last_processed_at DESC
''')
indapur_completed = cur.fetchall()
print(f"\nIndapur Taluka (Code 14) Progress so far: {len(indapur_completed)} villages completed:")
for row in indapur_completed[:15]:
    print(f"  - {row[0]}: {row[2]} Gats, {row[3]} Landholders ({row[4]})")

# Check if any village was partially downloaded in Indapur
cur.execute('''
    SELECT v.village_id, v.village_name, v.giscode, COUNT(f.field_id) as plot_cnt
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
    LEFT JOIN fields f ON v.village_id = f.village_id
    JOIN village_extraction_progress p ON v.village_id = p.village_id
    WHERE t.taluka_code = '14' AND p.processing_status != 'COMPLETED'
    GROUP BY v.village_id
    HAVING plot_cnt > 0
''')
partial = cur.fetchall()
if partial:
    print(f"\nPartially downloaded village in progress (ready for next run):")
    for r in partial:
        print(f"  - {r[1]} (GIS: {r[2]}): {r[3]} plots already in DB")

conn.close()

# 4. Check files in Pune_District_Gat_Data
base_out = "Pune_District_Gat_Data"
print("\nDeliverables Directory Summary:")
for taluka_folder in sorted(os.listdir(base_out)):
    t_path = os.path.join(base_out, taluka_folder)
    if os.path.isdir(t_path):
        villages_in_dir = [d for d in os.listdir(t_path) if os.path.isdir(os.path.join(t_path, d))]
        print(f"  📁 {taluka_folder}/ : {len(villages_in_dir)} village folders")
