"""Probes live Mahabhumi BhuNaksha WMS GetFeatureInfo & REST endpoints on the unextracted black polygons."""

import io
import sqlite3
import sys

import numpy as np
import requests
import urllib3
from PIL import Image
from shapely import wkt as shapely_wkt
from shapely.geometry import Point
from shapely.ops import unary_union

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

rext = s.post(f"{BASE}/rest/MapInfo/getVVVVExtentGeoref", data={"state": "27", "giscode": GIS, "srs": "4326"}, verify=False, timeout=15).json()
xmin, ymin, xmax, ymax = float(rext["xmin"]), float(rext["ymin"]), float(rext["xmax"]), float(rext["ymax"])
pad = 0.0015
bx0, by0, bx1, by1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
W, H = 2200, int(2200 * (by1 - by0) / ((bx1 - bx0) * np.cos(np.radians(18.28))))

# Fetch WMS VILLAGE_MAP RGBA to find interior tan pixels (alpha > 0, not black border) OUTSIDE our 424 extracted polygons!
params = {
    "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
    "FORMAT": "image/png", "TRANSPARENT": "true",
    "LAYERS": "VILLAGE_MAP", "STYLES": "VILLAGE_MAP",
    "state": "27", "gis_code": GIS, "overlay_codes": "",
    "SRS": "EPSG:4326", "BBOX": f"{bx0},{by0},{bx1},{by1}",
    "WIDTH": str(W), "HEIGHT": str(H),
}
wms_im = Image.open(io.BytesIO(s.get(f"{BASE}/WMS", params=params, verify=False, timeout=30).content)).convert("RGBA")
arr = np.array(wms_im)

# Load 424 extracted polygons
conn = sqlite3.connect(DEFAULT_DB_PATH)
cur = conn.cursor()
cur.execute("SELECT f.geometry_wkt_wgs84 FROM fields f JOIN villages v ON f.village_id=v.village_id WHERE v.village_code=?", (AMBI_CODE,))
ext_polys = []
for (wkt_s,) in cur.fetchall():
    g = shapely_wkt.loads(wkt_s)
    ext_polys.extend(list(g.geoms) if g.geom_type == "MultiPolygon" else [g])
conn.close()
ext_union = unary_union(ext_polys)

# Rasterize ext_union to compare pixel mask vs WMS colored village pixels
import cv2
ext_mask = np.zeros((H, W), dtype=np.uint8)
for sg in ext_polys:
    pts = np.array([((x - bx0) / (bx1 - bx0) * W, (by1 - y) / (by1 - by0) * H) for x, y in sg.exterior.coords], dtype=np.int32)
    cv2.fillPoly(ext_mask, [pts], 1)

# Tan interior fill in WMS has alpha > 200 and light warm color (R > 210, G > 180)
wms_fill = (arr[:, :, 3] > 200) & (arr[:, :, 0] > 210) & (arr[:, :, 1] > 180)
unextracted_px = wms_fill & (ext_mask == 0)

total_wms_px = int(wms_fill.sum())
missing_wms_px = int(unextracted_px.sum())
print(f"WMS Total Village Pixels: {total_wms_px:,}")
print(f"Extracted 424 Gats Cover: {total_wms_px - missing_wms_px:,} px ({100*(total_wms_px-missing_wms_px)/total_wms_px:.2f}%)")
print(f"Unextracted WMS Village Pixels: {missing_wms_px:,} px ({100*missing_wms_px/total_wms_px:.2f}%)")

# Connected components of unextracted pixels (> 80 px each) to find the exact missing farms/blocks!
num_lbl, lbl_img, stats, centroids = cv2.connectedComponentsWithStats(unextracted_px.astype(np.uint8), connectivity=4)
big_comps = []
for cid in range(1, num_lbl):
    area_px = int(stats[cid, cv2.CC_STAT_AREA])
    if area_px >= 250:
        cx, cy = centroids[cid]
        lon = bx0 + (cx / W) * (bx1 - bx0)
        lat = by1 - (cy / H) * (by1 - by0)
        big_comps.append((area_px, int(cx), int(cy), lon, lat))

big_comps.sort(reverse=True)
print(f"\nFound {len(big_comps)} distinct missing WMS blocks (>= 250 px each). Probing top 10 via WMS GetFeatureInfo & MapInfo REST:")

for area_px, cx, cy, lon, lat in big_comps[:10]:
    # 1. Try WMS GetFeatureInfo
    gfi = dict(params)
    gfi.update({
        "REQUEST": "GetFeatureInfo",
        "QUERY_LAYERS": "VILLAGE_MAP",
        "INFO_FORMAT": "application/json",
        "X": str(cx),
        "Y": str(cy),
        "FEATURE_COUNT": "5",
    })
    r1 = s.get(f"{BASE}/WMS", params=gfi, verify=False, timeout=10)
    # 2. Try MapInfo REST endpoints seen in BhuNaksha JS (check geojson/point endpoints)
    r2 = s.post(f"{BASE}/rest/MapInfo/getPlotInfoFromPoint", data={"state": "27", "giscode": GIS, "x": str(lon), "y": str(lat), "srs": "4326"}, verify=False, timeout=10)
    r3 = s.post(f"{BASE}/rest/MapInfo/getPlotInfoByXY", data={"state": "27", "giscode": GIS, "x": str(lon), "y": str(lat), "srs": "4326"}, verify=False, timeout=10)
    print(f"  Block ({area_px} px) at ({lon:.5f}, {lat:.5f}) px=({cx},{cy}):")
    print(f"    GFI HTTP={r1.status_code} {r1.headers.get('content-type')}: {r1.text[:140]}")
    print(f"    getPlotInfoFromPoint HTTP={r2.status_code}: {r2.text[:100]}")
    print(f"    getPlotInfoByXY HTTP={r3.status_code}: {r3.text[:100]}")
