import math
import os
import io
import requests
from PIL import Image, ImageDraw
import xml.etree.ElementTree as ET
import sqlite3

# Load raw database geometries for Ambi Budruk
db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('''
    SELECT f.gat_no, f.geometry_wkt_wgs84, f.centroid_lon, f.centroid_lat
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE (v.village_name LIKE '%आंबी बुद्रुक%' OR v.village_code = '27250013001')
      AND CAST(f.gat_no AS INTEGER) IN (194, 195, 196, 197, 198, 199, 200, 201, 202, 203, 204, 205)
''')
raw_fields = cur.fetchall()
conn.close()

def parse_wkt_rings(geom_wkt):
    clean = geom_wkt.replace("MULTIPOLYGON(((", "").replace("POLYGON((", "").replace(")))", "").replace("))", "").strip()
    pts = []
    for token in clean.split(','):
        p = token.strip().split()
        if len(p) >= 2:
            try:
                pts.append((float(p[0]), float(p[1])))
            except ValueError:
                pass
    return pts

# The exact area around Hotel Yashoda & Salunkhe poultry farm
min_lon, min_lat = 74.270, 18.275
max_lon, max_lat = 74.278, 18.283
zoom = 18
n = 2.0 ** zoom
x_start = int((min_lon + 180.0) / 360.0 * n)
x_end = int((max_lon + 180.0) / 360.0 * n)
y_start = int((1.0 - math.asinh(math.tan(math.radians(max_lat))) / math.pi) / 2.0 * n)
y_end = int((1.0 - math.asinh(math.tan(math.radians(min_lat))) / math.pi) / 2.0 * n)

def num2deg(xtile, ytile, z):
    n = 2.0 ** z
    lon = xtile / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ytile / n))))
    return lat, lon

tl_lat, tl_lon = num2deg(x_start, y_start, zoom)
br_lat, br_lon = num2deg(x_end + 1, y_end + 1, zoom)

# Load base satellite image
sat_base = Image.open(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_sat_raw.png")
width, height = sat_base.size

def proj(lon, lat):
    x = (lon - tl_lon) / (br_lon - tl_lon) * width
    def lat_to_y(l):
        rad = math.radians(l)
        return math.log(math.tan(math.pi / 4 + rad / 2))
    y_min_m = lat_to_y(tl_lat)
    y_max_m = lat_to_y(br_lat)
    y_val_m = lat_to_y(lat)
    y = (y_min_m - y_val_m) / (y_min_m - y_max_m) * height
    return x, y

m_lon = 105822.0
m_lat = 110680.0

# In raw data:
# Raw coordinates have NO shift.
# Current had dx = -10.5m, dy = +14.6m (which was about 45m too far south).
# That means from raw data, dy needs to be around +14.6m + 45m = +60m to +70m!
# Let's test shifts from raw data:
# dx = -15m, 0m, +15m
# dy = +55m, +65m, +75m

test_shifts = [
    (0.0, 60.0),
    (10.0, 60.0),
    (-10.0, 60.0),
    (0.0, 70.0),
    (10.0, 70.0),
    (-10.0, 70.0),
    (5.0, 65.0),
    (-5.0, 65.0)
]

for dx_m, dy_m in test_shifts:
    im_c = sat_base.copy()
    draw = ImageDraw.Draw(im_c)
    dx_deg = dx_m / m_lon
    dy_deg = dy_m / m_lat
    
    for gat, wkt, clon, clat in raw_fields:
        pts = parse_wkt_rings(wkt)
        calib_pts = [(p[0] + dx_deg, p[1] + dy_deg) for p in pts]
        pix_pts = [proj(p[0], p[1]) for p in calib_pts]
        draw.line(pix_pts, fill=(255, 215, 0), width=3)
        cx = sum(p[0] for p in pix_pts) / len(pix_pts)
        cy = sum(p[1] for p in pix_pts) / len(pix_pts)
        draw.text((cx, cy), str(gat), fill=(255, 255, 255))
        
    draw.rectangle([(10, 10), (450, 60)], fill=(0, 0, 0, 180))
    draw.text((20, 20), f"Ambi Shift: dx={dx_m:+.1f}m, dy={dy_m:+.1f}m", fill=(255, 215, 0))
    
    # Crop central area (Gats 198-201 and highway)
    crop = im_c.crop((int(width * 0.15), int(height * 0.25), int(width * 0.85), int(height * 0.85)))
    out_p = rf"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_shift_dx_{int(dx_m)}_dy_{int(dy_m)}.png"
    crop.save(out_p)

print("All test shifts evaluated and saved.")
