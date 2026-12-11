"""Saves high-res crops of the largest missing WMS blocks vs extracted red overlays & checks BhuNaksha JS click endpoints."""

import io
import os
import re
import sqlite3
import sys

import cv2
import numpy as np
import requests
import urllib3
from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt

urllib3.disable_warnings()

BASE = "https://mahabhunakasha.mahabhumi.gov.in"
s = requests.Session()
s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"})

# Check live JS endpoints in georef.js on mahabhunakasha.mahabhumi.gov.in if accessible
for js_path in ["/27/index.html", "/js/georef.js", "/27/georef.js", "/georef.js"]:
    try:
        r = s.get(BASE + js_path, verify=False, timeout=8)
        if r.status_code == 200 and len(r.text) > 500:
            eps = sorted(set(re.findall(r"rest/[A-Za-z0-9_/]+", r.text)))
            print(f"Live {js_path} (HTTP 200, len={len(r.text)}): REST endpoints={eps}")
    except Exception as e:
        pass

# Also crop 2 high-res regions of ambi_official_bhunaksha_wms_compare.png to inspect missing blocks cleanly
img_p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_official_bhunaksha_wms_compare.png"
im = Image.open(img_p)
W_tot, H_tot = im.size
W = (W_tot - 20) // 2
# Crop top-left/top-center of RIGHT panel (with red overlay) AND LEFT panel (official text)
top_left_l = im.crop((150, 50 + 50, 1250, 50 + 950))
top_left_r = im.crop((W + 20 + 150, 50 + 50, W + 20 + 1250, 50 + 950))
mid_r = im.crop((W + 20 + 350, 50 + 900, W + 20 + 1650, 50 + 1850))

combo = Image.new("RGB", (top_left_l.width * 2 + 10, top_left_l.height), (20, 20, 20))
combo.paste(top_left_l, (0, 0))
combo.paste(top_left_r, (top_left_l.width + 10, 0))
combo.save(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\wms_missing_zoom_top.png")
mid_r.save(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\wms_missing_zoom_mid.png")
print("Saved high-res missing WMS block zoom crops.")
