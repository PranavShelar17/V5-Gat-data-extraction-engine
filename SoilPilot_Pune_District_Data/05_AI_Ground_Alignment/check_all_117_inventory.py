"""Pre-flight audit across all 117 Baramati villages before batch full-BhuNaksha recovery + AI alignment."""

import os
import sqlite3
import sys

from scipy import sparse
from shapely import wkt as shapely_wkt

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
sys.path.insert(0, r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data")
from baramati_village_mapping import BARAMATI_VILLAGE_NAMES
from geo_utils import DEFAULT_DB_PATH

print("scipy.sparse import OK:", sparse.csr_matrix is not None)

conn = sqlite3.connect(DEFAULT_DB_PATH)
cur = conn.cursor()
cur.execute("PRAGMA table_info(villages)")
print("villages columns:", [r[1] for r in cur.fetchall()])

cur.execute("""
    SELECT v.village_id, v.village_code, v.village_name, v.giscode, COUNT(f.field_id) as cnt,
           MIN(f.centroid_lon), MAX(f.centroid_lon), MIN(f.centroid_lat), MAX(f.centroid_lat)
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
    LEFT JOIN fields f ON f.village_id = v.village_id
    WHERE t.taluka_code = '13'
    GROUP BY v.village_id
    ORDER BY v.village_name
""")
villages = cur.fetchall()
print(f"Total Baramati villages: {len(villages)}")

missing_gis = [v for v in villages if not v[3]]
missing_en = [v for v in villages if str(v[1]) not in BARAMATI_VILLAGE_NAMES]
zero_fields = [v for v in villages if v[4] == 0]
small_villages = [(v[2], BARAMATI_VILLAGE_NAMES.get(str(v[1])), v[4]) for v in villages if v[4] < 100]
big_villages = sorted([(v[4], v[2], BARAMATI_VILLAGE_NAMES.get(str(v[1])), round((v[6]-v[5])*105822, 0), round((v[8]-v[7])*110680, 0)) for v in villages], reverse=True)

print(f"Missing giscode: {len(missing_gis)} | Missing English name map: {len(missing_en)} | Zero fields: {len(zero_fields)}")
print(f"Small villages (<100 Gats): {len(small_villages)} -> {small_villages[:10]}")
print("Top 8 largest villages (Gats, Marathi, English, width_m, height_m):")
for b in big_villages[:8]:
    print(" ", b)

# Check if any field across Baramati has >1 MultiPolygon part or holes
cur.execute("""
    SELECT v.village_name, f.gat_no, f.geometry_wkt_wgs84
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    JOIN talukas t ON v.taluka_id = t.taluka_id
    WHERE t.taluka_code = '13'
""")
mp_gt1 = 0
holes_cnt = 0
for vn, gat, wkt_s in cur.fetchall():
    if not wkt_s:
        continue
    g = shapely_wkt.loads(wkt_s)
    if g.geom_type == "MultiPolygon" and len(g.geoms) > 1:
        mp_gt1 += 1
    parts = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
    for p in parts:
        if len(p.interiors) > 0:
            holes_cnt += 1
conn.close()
print(f"Total MultiPolygons >1 part across all 51,931 Gats: {mp_gt1} | Polygons with holes: {holes_cnt}")
