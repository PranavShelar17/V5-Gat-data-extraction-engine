import sqlite3

db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Let's search owners in Ambi Budruk for "जगतप" or "जगताप" (Jagtap Properties) or "घुमाई"
cur.execute('''
    SELECT f.gat_no, f.centroid_lon, f.centroid_lat, o.holder_name, o.khata_no
    FROM field_owners o
    JOIN fields f ON o.field_id = f.field_id
    WHERE f.village_id = (SELECT village_id FROM villages WHERE village_code = '272500130317150000')
      AND (o.holder_name LIKE '%जगताप%' OR o.holder_name LIKE '%देवी%' OR o.holder_name LIKE '%देवस्थान%')
''')
matches = cur.fetchall()
print(f"Found {len(matches)} matches for Jagtap / Devasthan in Ambi Budruk:")
for m in matches[:15]:
    print(f"  Gat {m[0]}: lon={m[1]:.5f}, lat={m[2]:.5f}, holder={m[3]}")
conn.close()
