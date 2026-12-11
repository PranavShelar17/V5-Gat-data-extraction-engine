"""Checks where missing Gats 12..14, 274, 392..465 sit spatially relative to neighbors & checks raw extraction logs/files."""

import csv
import os
import sqlite3
import sys

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
from geo_utils import DEFAULT_DB_PATH

AMBI_CODE = "272500130317150000"
DATA_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data"

# 1. Inspect neighboring Gats around the gaps (10..16, 265..278, 385..391, 466..498)
conn = sqlite3.connect(DEFAULT_DB_PATH)
cur = conn.cursor()
cur.execute(
    """
    SELECT f.gat_no, f.centroid_lon, f.centroid_lat, f.area_sqm, f.recorded_area_ha
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_code = ?
    ORDER BY CAST(f.gat_no AS INTEGER), f.gat_no
    """,
    (AMBI_CODE,),
)
rows = cur.fetchall()
conn.close()

print("Total rows in SQLite for Ambi Budruk:", len(rows))
print("\nNeighbor Gats around missing sequence blocks:")
for gat, lon, lat, asqm, rha in rows:
    try:
        gnum = int(str(gat).split("/")[0])
    except ValueError:
        continue
    if gnum in range(9, 18) or gnum in range(266, 278) or gnum in range(388, 393) or gnum in range(464, 472):
        print(f"  Gat {gat:<6}: lon={lon:.5f}, lat={lat:.5f}, area={asqm:.1f} m2, rec_ha={rha}")

# 2. Check Extraction Summary CSV and Validation/Logs folders
for sub in ["02_Raw_Extracted_Data", "08_Data_Validation", "09_Extraction_Logs", "10_Documentation"]:
    p = os.path.join(DATA_ROOT, sub)
    if os.path.exists(p):
        items = os.listdir(p)
        print(f"\nFolder {sub} ({len(items)} items): {items[:15]}")

csv_summary = os.path.join(DATA_ROOT, "Baramati_Taluka_Extraction_Summary.csv")
if os.path.exists(csv_summary):
    with open(csv_summary, encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        hdr = next(reader, None)
        print("\nBaramati_Taluka_Extraction_Summary.csv header:", hdr)
        for row in reader:
            joined = " ".join(row).lower()
            if "ambi" in joined or "आंबी" in joined or "31715" in joined:
                print("  Match row:", row)

# Check Ambi Budruk directory in 02_Raw_Extracted_Data or Pune_District_Gat_Data
for dirpath in [
    os.path.join(DATA_ROOT, "01_Original_Authorised_Data"),
    os.path.join(DATA_ROOT, "02_Raw_Extracted_Data"),
    r"C:\Users\Admin\Desktop\gat data\Pune_District_Gat_Data\Baramati\Ambi_Budruk",
]:
    if os.path.exists(dirpath):
        print(f"\nContents of {dirpath}:", os.listdir(dirpath)[:20])
