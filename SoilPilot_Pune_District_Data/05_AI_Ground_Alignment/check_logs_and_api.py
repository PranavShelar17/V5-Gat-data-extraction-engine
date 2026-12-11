"""Checks extraction logs, Failed_Records.xlsx, and live BhuNaksha API for Ambi Budruk missing sequence Gats."""

import json
import os
import sys

import requests
import urllib3

urllib3.disable_warnings()

# 1. Check logs for Ambi Budruk / 31715
log_dir = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\09_Extraction_Logs"
for fname in os.listdir(log_dir):
    fpath = os.path.join(log_dir, fname)
    with open(fpath, encoding="utf-8", errors="replace") as f:
        hits = [ln.strip() for ln in f if "31715" in ln or "आंबी बुद्रुक" in ln or "Ambi_Budruk" in ln]
    print(f"Log {fname}: {len(hits)} Ambi Budruk hits")
    for h in hits[:12]:
        print(" ", h[:180])

# 2. Check Failed_Records.xlsx if present (try openpyxl via global or zipfile XML inspect)
failed_xlsx = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\08_Data_Validation\Failed_Records.xlsx"
if os.path.exists(failed_xlsx):
    import zipfile, xml.etree.ElementTree as ET
    with zipfile.ZipFile(failed_xlsx) as z:
        print("\nFailed_Records.xlsx contents:", z.namelist())
        for name in z.namelist():
            if name.endswith(".xml") and ("sharedStrings" in name or "sheet" in name):
                txt = z.open(name).read().decode("utf-8", errors="replace")
                if "31715" in txt or "आंबी" in txt or "Ambi" in txt:
                    print(f"  Ambi reference found inside {name}!")

# 3. Query live BhuNaksha portal for Ambi Budruk GIS code RVM2513272500130317150000
BASE = "https://mahabhunakasha.mahabhumi.gov.in"
GIS = "RVM2513272500130317150000"
s = requests.Session()
s.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    "Referer": f"{BASE}/27/index.html",
    "Origin": BASE,
    "X-Requested-With": "XMLHttpRequest",
})
try:
    r0 = s.get(f"{BASE}/27/index.html", verify=False, timeout=12)
    print(f"\nBhuNaksha index status: {r0.status_code}")
    rk = s.post(f"{BASE}/rest/VillageMapService/kidelistFromGisCodeMH", data={"state": "27", "logedLevels": GIS}, verify=False, timeout=15)
    print(f"kidelist status: {rk.status_code}, length: {len(rk.text)}")
    if rk.status_code == 200:
        plots = rk.json()
        print(f"Live BhuNaksha kidelist count for Ambi Budruk: {len(plots)}")
        print("Sample tail of kidelist:", plots[-20:])
        for probe in ["12", "13", "274", "392", "400", "450", "465", "GAOTHAN", "gaothan"]:
            rp = s.post(f"{BASE}/rest/MapInfo/getPlotInfo", data={"state": "27", "giscode": GIS, "plotno": probe, "srs": "4326"}, verify=False, timeout=10)
            txt = rp.text.strip()
            has_geom = "has_geom" if ("coordinates" in txt or "POLYGON" in txt or "wkt" in txt.lower() or len(txt) > 80) else "empty"
            print(f"  Probe getPlotInfo({probe}): HTTP {rp.status_code}, len={len(txt)} -> {txt[:120]}")
except Exception as e:
    print(f"Live portal check error: {e}")
