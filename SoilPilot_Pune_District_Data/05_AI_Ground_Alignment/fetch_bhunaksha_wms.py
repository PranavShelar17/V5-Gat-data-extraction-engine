"""Fetches BhuNaksha official live WMS VILLAGE_MAP & extent for Ambi Budruk and compares against the 424 extracted Gats."""

import io
import json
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
from geo_utils import DEFAULT_DB_PATH

BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"
AMBI_CODE = "272500130317150000"

s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"{BASE}/27/index.html",
    "Origin": BASE,
})
s.get(f"{BASE}/27/index.html", verify=False, timeout=12)

# 1. Fetch official village extent from BhuNaksha
rext = s.post(f"{BASE}/rest/MapInfo/getVVVVExtentGeoref", data={"state": "27", "giscode": GIS, "srs": "4326"}, verify=False, timeout=15)
print("getVVVVExtentGeoref HTTP:", rext.status_code, rext.text[:300])
ext = rext.json()
xmin, ymin, xmax, ymax = float(ext["xmin"]), float(ext["ymin"]), float(ext["xmax"]), float(ext["ymax"])
print(f"Official BhuNaksha Village Extent (EPSG:4326): lon=[{xmin:.5f}..{xmax:.5f}], lat=[{ymin:.5f}..{ymax:.5f}]")

# Also probe WMS GetFeatureInfo / WMS VILLAGE_MAP across the whole extent
pad = 0.0015
bx0, by0, bx1, by1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
W, H = 2200, int(2200 * (by1 - by0) / ((bx1 - bx0) * np.cos(np.radians(18.28))))
params = {
    "SERVICE": "WMS",
    "VERSION": "1.1.1",
    "REQUEST": "GetMap",
    "FORMAT": "image/png",
    "TRANSPARENT": "true",
    "LAYERS": "VILLAGE_MAP",
    "STYLES": "VILLAGE_MAP",
    "state": "27",
    "gis_code": GIS,
    "overlay_codes": "",
    "SRS": "EPSG:4326",
    "BBOX": f"{bx0},{by0},{bx1},{by1}",
    "WIDTH": str(W),
    "HEIGHT": str(H),
}
rwms = s.get(f"{BASE}/WMS", params=params, verify=False, timeout=30)
print(f"WMS GetMap HTTP: {rwms.status_code}, content-type={rwms.headers.get('content-type')}, bytes={len(rwms.content)}")
if rwms.status_code == 200 and "image" in rwms.headers.get("content-type", ""):
    wms_rgba = Image.open(io.BytesIO(rwms.content)).convert("RGBA")
    # Composite onto clean white background for crisp legibility
    bg_white = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    wms_full = Image.alpha_composite(bg_white, wms_rgba).convert("RGB")

    # Compare side-by-side with our 424 raw extracted BhuNaksha Gats overlaid in Red!
    overlay = wms_full.copy()
    draw = ImageDraw.Draw(overlay)
    conn = sqlite3.connect(DEFAULT_DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT f.gat_no, f.geometry_wkt_wgs84 FROM fields f JOIN villages v ON f.village_id=v.village_id WHERE v.village_code=?",
        (AMBI_CODE,),
    )
    rows = cur.fetchall()
    conn.close()

    def to_px(lo, la):
        px = (lo - bx0) / (bx1 - bx0) * W
        py = (by1 - la) / (by1 - by0) * H
        return px, py

    for gat, wkt_s in rows:
        g = shapely_wkt.loads(wkt_s)
        for sg in (list(g.geoms) if g.geom_type == "MultiPolygon" else [g]):
            pts = [to_px(x, y) for x, y in sg.exterior.coords]
            draw.line(pts, fill=(220, 30, 30), width=2)

    board = Image.new("RGB", (W * 2 + 20, H + 50), (30, 30, 30))
    board.paste(wms_full, (0, 50))
    board.paste(overlay, (W + 20, 50))
    db = ImageDraw.Draw(board)
    db.text((15, 16), "1. OFFICIAL LIVE MAHABHUNAKSHA WMS VILLAGE_MAP (With Gov Labels/Gaps)", fill=(255, 255, 255))
    db.text((W + 35, 16), f"2. RED = All {len(rows)} Extracted Gats Overlaid on Official WMS Map", fill=(255, 110, 110))

    out_p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_official_bhunaksha_wms_compare.png"
    board.save(out_p)
    print(f"Saved official BhuNaksha WMS comparison: {out_p}")
else:
    print("WMS failed:", rwms.text[:300])
