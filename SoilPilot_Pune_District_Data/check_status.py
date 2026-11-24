import sqlite3
import os

db_path = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
conn = sqlite3.connect(db_path)
c = conn.cursor()

c.execute("SELECT COUNT(*) FROM fields")
total_fields = c.fetchone()[0]

c.execute("SELECT COUNT(*) FROM field_owners")
total_owners = c.fetchone()[0]

print("================================================================================")
print(f"CADASTRAL EXTRACTION METRICS (PUNE DISTRICT - SOILPILOT)")
print("================================================================================")
print(f"Total Gat Boundaries Extracted & Validated in DB: {total_fields:,}")
print(f"Total Recorded Landholders Extracted & Validated in DB: {total_owners:,}")

c.execute("""
    SELECT village_name, total_gats_identified, gats_extracted, holder_records_obtained, processing_status, last_processed_at
    FROM village_extraction_progress
    WHERE processing_status != 'PENDING'
    ORDER BY last_processed_at DESC
""")
rows = c.fetchall()

print(f"\nVillages Processed or In-Progress in Database ({len(rows)} villages):")
print("-" * 88)
print(f"{'Village Name':<20} | {'Identified':<10} | {'Extracted':<10} | {'Landholders':<12} | {'Status':<12} | {'Completed At'}")
print("-" * 88)
for r in rows:
    vname, identified, extracted, holders, status, completed_at = r
    print(f"{vname:<20} | {str(identified):<10} | {str(extracted):<10} | {str(holders):<12} | {status:<12} | {str(completed_at)}")

# Check Baramati total villages count
c.execute("""
    SELECT COUNT(*) FROM village_extraction_progress 
    WHERE taluka_name IN ('बारामती', 'Baramati')
""")
total_baramati = c.fetchone()[0]

c.execute("""
    SELECT COUNT(*) FROM village_extraction_progress 
    WHERE taluka_name IN ('बारामती', 'Baramati') AND processing_status = 'COMPLETED'
""")
completed_baramati = c.fetchone()[0]

print("-" * 88)
print(f"Baramati Taluka Summary: {completed_baramati} completed out of {total_baramati} villages.")

conn.close()

# Check folders and files details
base_dir = r'Pune_District_Gat_Data/Baramati'
print("\n" + "=" * 88)
print("COMPLETED DELIVERABLE VILLAGE FOLDERS IN Pune_District_Gat_Data/Baramati:")
print("=" * 88)

completed = []
for d in sorted(os.listdir(base_dir)):
    p = os.path.join(base_dir, d)
    if os.path.isdir(p):
        files = os.listdir(p)
        if 'Gat_Boundaries.geojson' in files and 'Gat_Boundaries.kml' in files and 'Gat_Holder_List.csv' in files:
            g_sz = os.path.getsize(os.path.join(p, 'Gat_Boundaries.geojson')) / 1024
            k_sz = os.path.getsize(os.path.join(p, 'Gat_Boundaries.kml')) / 1024
            c_sz = os.path.getsize(os.path.join(p, 'Gat_Holder_List.csv')) / 1024
            completed.append((d, g_sz, k_sz, c_sz))

print(f"Total Completed Village Folders with all 3 files: {len(completed)}")
print(f"{'Folder Name':<25} | {'GeoJSON [KB]':<15} | {'KML [KB]':<12} | {'CSV [KB]':<12}")
print("-" * 75)
for d, g, k, c in completed:
    print(f"{d:<25} | {g:<15.1f} | {k:<12.1f} | {c:<12.1f}")
