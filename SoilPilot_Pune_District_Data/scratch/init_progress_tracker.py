import sqlite3
from datetime import datetime

db_path = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Create Progress Tracking Table
cur.execute('''
CREATE TABLE IF NOT EXISTS village_extraction_progress (
    progress_id INTEGER PRIMARY KEY AUTOINCREMENT,
    village_id INTEGER UNIQUE NOT NULL REFERENCES villages(village_id),
    district_name TEXT DEFAULT 'Pune',
    taluka_name TEXT NOT NULL,
    village_name TEXT NOT NULL,
    village_code TEXT NOT NULL,
    giscode TEXT NOT NULL,
    total_gats_identified INTEGER DEFAULT 0,
    gats_extracted INTEGER DEFAULT 0,
    geometries_obtained INTEGER DEFAULT 0,
    holder_records_obtained INTEGER DEFAULT 0,
    missing_holder_records INTEGER DEFAULT 0,
    invalid_geometries INTEGER DEFAULT 0,
    failed_records INTEGER DEFAULT 0,
    permission_restricted_records INTEGER DEFAULT 0,
    processing_status TEXT NOT NULL DEFAULT 'PENDING',
    last_processed_at TEXT
);
''')

# Populate with all 1903 villages
cur.execute('''
    SELECT v.village_id, t.taluka_name, v.village_name, v.village_code, v.giscode, v.data_status
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
''')
villages = cur.fetchall()

for v in villages:
    vid, tname, vname, vcode, gisc, dstatus = v
    cur.execute('''
        INSERT OR IGNORE INTO village_extraction_progress (
            village_id, taluka_name, village_name, village_code, giscode, processing_status
        ) VALUES (?, ?, ?, ?, ?, ?)
    ''', (vid, tname, vname, vcode, gisc, 'PENDING' if dstatus == 'Available' else 'DATA_UNAVAILABLE'))

# Update Completed Villages:
# 1. Malegaon Budruk (village_id = 937)
cur.execute('''
    SELECT COUNT(*), SUM(CASE WHEN geometry_wkt_wgs84 IS NOT NULL THEN 1 ELSE 0 END)
    FROM fields WHERE village_id = 937
''')
f_cnt, g_cnt = cur.fetchone()
cur.execute('''
    SELECT COUNT(*) FROM field_owners WHERE field_id IN (SELECT field_id FROM fields WHERE village_id = 937)
''')
o_cnt = cur.fetchone()[0]

cur.execute('''
    UPDATE village_extraction_progress SET
        total_gats_identified = 651,
        gats_extracted = ?,
        geometries_obtained = ?,
        holder_records_obtained = ?,
        processing_status = 'COMPLETED',
        last_processed_at = '2026-11-19 12:15:00'
    WHERE village_id = 937
''', (f_cnt, g_cnt, o_cnt))

# 2. Amrapur (village_id = 473)
cur.execute('''
    SELECT COUNT(*), SUM(CASE WHEN geometry_wkt_wgs84 IS NOT NULL THEN 1 ELSE 0 END)
    FROM fields WHERE village_id = 473
''')
f_cnt2, g_cnt2 = cur.fetchone()
cur.execute('''
    SELECT COUNT(*) FROM field_owners WHERE field_id IN (SELECT field_id FROM fields WHERE village_id = 473)
''')
o_cnt2 = cur.fetchone()[0]

cur.execute('''
    UPDATE village_extraction_progress SET
        total_gats_identified = 16,
        gats_extracted = ?,
        geometries_obtained = ?,
        holder_records_obtained = ?,
        processing_status = 'COMPLETED',
        last_processed_at = '2026-11-19 12:18:00'
    WHERE village_id = 473
''', (f_cnt2, g_cnt2, o_cnt2))

conn.commit()

# Print statistics
cur.execute('SELECT COUNT(*) FROM village_extraction_progress')
tot = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM village_extraction_progress WHERE processing_status = 'COMPLETED'")
comp = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM village_extraction_progress WHERE processing_status = 'PENDING'")
pend = cur.fetchone()[0]
cur.execute("SELECT SUM(gats_extracted), SUM(holder_records_obtained) FROM village_extraction_progress")
g_tot, h_tot = cur.fetchone()

print(f"Tracking Database Updated: {tot} villages tracked.")
print(f"Completed Villages: {comp}")
print(f"Pending Villages: {pend}")
print(f"Total Gats Extracted Across Completed Villages: {g_tot}")
print(f"Total Holders Extracted: {h_tot}")

conn.close()
