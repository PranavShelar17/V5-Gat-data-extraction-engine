import math
import os
import io
import requests
from PIL import Image, ImageDraw, ImageFont
import xml.etree.ElementTree as ET

# Load raw database geometries for Ambi Budruk
import sqlite3
db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('''
    SELECT f.gat_no, f.geometry_wkt_wgs84, f.centroid_lon, f.centroid_lat
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_name LIKE '%आंबी बुद्रुक%' OR v.village_code = '27250013001'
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

# Area around Gats 198-205 along highway
min_lon, min_lat = 74.270, 18.275
max_lon, max_lat = 74.279, 18.283

# Let's inspect the zoom 18 satellite tiles for maximum detail
zoom = 18
x_min, y_min = 185155, 117525 # let's calculate exact tile numbers
lat_rad = math.radians(max_lat)
n = 2.0 ** zoom
x_start = int((min_lon + 180.0) / 360.0 * n)
x_end = int((max_lon + 180.0) / 360.0 * n)
y_start = int((1.0 - math.asinh(math.tan(math.radians(max_lat))) / math.pi) / 2.0 * n)
y_end = int((1.0 - math.asinh(math.tan(math.radians(min_lat))) / math.pi) / 2.0 * n)

width = (x_end - x_start + 1) * 256
height = (y_end - y_start + 1) * 256

stitched = Image.new('RGB', (width, height))
headers = {'User-Agent': 'Mozilla/5.0'}
for x in range(x_start, x_end + 1):
    for y in range(y_start, y_end + 1):
        url = f"https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={zoom}"
        try:
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                t = Image.open(io.BytesIO(r.content))
                stitched.paste(t, ((x - x_start) * 256, (y - y_start) * 256))
        except Exception as e:
            pass

def num2deg(xtile, ytile, z):
    n = 2.0 ** z
    lon = xtile / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * ytile / n))))
    return lat, lon

tl_lat, tl_lon = num2deg(x_start, y_start, zoom)
br_lat, br_lon = num2deg(x_end + 1, y_end + 1, zoom)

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

# Current shift in Ambi Budruk was approximately:
# dx = -13.74m, dy = +14.91m from IDW
# Let's test different candidate shifts around that:
# Looking at the screenshot, the yellow polygons are SOUTH of where they should be!
# The road is at the bottom, and the yellow polygons spill over the road to the south.
# That means the yellow polygons need to move NORTH (dy positive) and possibly WEST or EAST.
# Let's test shifts: dy from +10m to +80m, dx from -40m to +40m
print(f"Stitched satellite image size: {width}x{height}")
stitched.save(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_sat_raw.png")
