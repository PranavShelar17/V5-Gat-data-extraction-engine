"""Checks neighboring Purandar/other taluka villages around Ambi Budruk AND fetches BhuNaksha official WMS village map."""

import os
import sqlite3
import sys

import numpy as np
import requests
import urllib3
from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt

urllib3.disable_warnings()

AI_ROOT = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment"
sys.path.insert(0, AI_ROOT)
from geo_utils import DEFAULT_DB_PATH, TO_UTM43N

AMBI_CODE = "272500130317150000"

conn = sqlite3.connect(DEFAULT_DB_PATH)
cur = conn.cursor()

# Check ALL talukas/villages in the entire Pune DB around Ambi Budruk bbox [74.255..74.300, 18.260..18.310]
cur.execute(
    """
    SELECT t.taluka_name, t.taluka_code, v.village_name, v.village_code, COUNT(*)
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    JOIN talukas t ON v.taluka_id = t.taluka_id
    WHERE f.centroid_lon BETWEEN 74.255 AND 74.300
      AND f.centroid_lat BETWEEN 18.260 AND 18.310
    GROUP BY v.village_id
    """
)
print("ALL Pune District villages in DB near Ambi Budruk:")
for r in cur.fetchall():
    print(" ", r)

# Also check distinct non-null/weird gat_no patterns in Baramati vs Ambi
cur.execute("SELECT DISTINCT gat_no FROM fields WHERE village_id=(SELECT village_id FROM villages WHERE village_code=?)", (AMBI_CODE,))
gats = [r[0] for r in cur.fetchall()]
print(f"\nSample weird/subdivision gat_nos in Ambi Budruk: {[g for g in gats if not g.isdigit()]}")

# Compute exact UTM43N bbox for Ambi Budruk for BhuNaksha WMS query
cur.execute(
    """
    SELECT f.geometry_wkt_wgs84 FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_code = ?
    """,
    (AMBI_CODE,),
)
xs, ys = [], []
for (wkt_s,) in cur.fetchall():
    g = shapely_wkt.loads(wkt_s)
    for sg in (list(g.geoms) if g.geom_type == "MultiPolygon" else [g]):
        tx, ty = TO_UTM43N.transform([p[0] for p in sg.exterior.coords], [p[1] for p in sg.exterior.coords])
        xs.extend(tx)
        ys.extend(ty)
conn.close()

minx, maxx = min(xs) - 200, max(xs) + 200
miny, maxy = min(ys) - 200, max(ys) + 200
print(f"Ambi UTM43N bbox (+200m pad): {minx:.1f}, {miny:.1f}, {maxx:.1f}, {maxy:.1f}")
