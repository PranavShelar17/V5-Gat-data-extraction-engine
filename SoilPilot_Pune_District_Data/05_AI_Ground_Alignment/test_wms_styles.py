"""Tests BhuNaksha WMS GetCapabilities & alternate styles/layers for crisp label-free boundaries."""

import io
import requests
import urllib3
from PIL import Image

urllib3.disable_warnings()
BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"

s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0", "Referer": f"{BASE}/27/index.html", "Origin": BASE})
s.get(f"{BASE}/27/index.html", verify=False, timeout=12)

# 1. Check GetCapabilities XML if returned
rc = s.get(f"{BASE}/WMS?SERVICE=WMS&VERSION=1.1.1&REQUEST=GetCapabilities", verify=False, timeout=12)
print("GetCapabilities status:", rc.status_code, "len:", len(rc.text))
if len(rc.text) > 100:
    print(rc.text[:1200])

# 2. Try different STYLES & high-res tile fetch around [74.268..74.284, 18.285..18.303]
bbox = "74.268,18.285,74.284,18.303"
for layer, style in [
    ("VILLAGE_MAP", ""),
    ("VILLAGE_MAP", "VILLAGE_MAP"),
    ("VILLAGE_MAP", "DEFAULT"),
    ("VILLAGE_MAP", "PLOT_OUTLINE"),
    ("PLOT_LIST", ""),
    ("PLOT_LIST", "PLOT_SELECTION"),
    ("VVVV_MAP", ""),
]:
    params = {
        "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
        "FORMAT": "image/png", "TRANSPARENT": "true",
        "LAYERS": layer, "STYLES": style,
        "state": "27", "gis_code": GIS, "giscode": GIS, "overlay_codes": "",
        "SRS": "EPSG:4326", "BBOX": bbox, "WIDTH": "1200", "HEIGHT": "1200",
    }
    r = s.get(f"{BASE}/WMS", params=params, verify=False, timeout=15)
    ct = r.headers.get("content-type", "")
    print(f"Test ({layer}, {style!r}): HTTP {r.status_code}, type={ct}, bytes={len(r.content)}")
    if r.status_code == 200 and "image" in ct and len(r.content) > 5000:
        im = Image.open(io.BytesIO(r.content))
        fname = f"test_wms_{layer}_{style or 'empty'}.png"
        im.save(rf"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\05_AI_Ground_Alignment\data_cache\{fname}")
