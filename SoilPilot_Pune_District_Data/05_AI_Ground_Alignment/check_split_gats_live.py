"""Checks live BhuNaksha getPlotInfo WKT for split Gats (268/D, 270, 277, 289, 294, 298, 202, 205, 206) vs SQLite."""

import sqlite3
import sys

import requests
import urllib3
from shapely import wkt as shapely_wkt

urllib3.disable_warnings()

BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"
AMBI_CODE = "272500130317150000"
DB = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"

s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"{BASE}/27/index.html",
    "Origin": BASE,
})
s.get(f"{BASE}/27/index.html", verify=False, timeout=12)

conn = sqlite3.connect(DB)
cur = conn.cursor()

for plotno in ["268/D", "268/B", "270", "277", "289", "294", "298", "202", "205", "206"]:
    r = s.post(f"{BASE}/rest/MapInfo/getPlotInfo", data={"state": "27", "giscode": GIS, "plotno": plotno, "srs": "4326"}, verify=False, timeout=15)
    raw_wkt = r.json().get("the_geom", "") if r.status_code == 200 else ""
    g_live = shapely_wkt.loads(raw_wkt) if raw_wkt else None
    n_live = len(g_live.geoms) if (g_live and g_live.geom_type == "MultiPolygon") else (1 if g_live else 0)

    cur.execute(
        "SELECT f.geometry_wkt_wgs84, f.area_sqm FROM fields f JOIN villages v ON f.village_id=v.village_id WHERE v.village_code=? AND f.gat_no=?",
        (AMBI_CODE, plotno),
    )
    row = cur.fetchone()
    g_db = shapely_wkt.loads(row[0]) if row and row[0] else None
    n_db = len(g_db.geoms) if (g_db and g_db.geom_type == "MultiPolygon") else (1 if g_db else 0)
    print(f"Gat {plotno:<6}: LIVE BhuNaksha parts={n_live} (geom={g_live.geom_type if g_live else None}, live_area={r.json().get('area')}) | DB parts={n_db} (db_area={row[1] if row else None})")

conn.close()
