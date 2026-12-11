import math
from PIL import Image, ImageDraw
import sqlite3

# Let's test the 2-point local gradient model for Ambi Budruk:
# South anchor: lat = 18.278, dx = -2.0m,  dy = +52.0m
# North anchor: lat = 18.290, dx = -30.0m, dy = -10.0m

lat_s, dx_s, dy_s = 18.278, -2.0, 52.0
lat_n, dx_n, dy_n = 18.290, -30.0, -10.0

def get_ambi_shift(lat):
    # Linear interpolation along latitude
    t = (lat - lat_s) / (lat_n - lat_s)
    # Clamp t between -0.2 and 1.2 to avoid runaway extrapolation
    t = max(-0.2, min(1.2, t))
    dx = dx_s + t * (dx_n - dx_s)
    dy = dy_s + t * (dy_n - dy_s)
    return dx, dy

print("Shift at South (Hotel Yashoda, lat 18.278):", get_ambi_shift(18.278))
print("Shift at Mid (lat 18.284):", get_ambi_shift(18.284))
print("Shift at North (Ghumai Devi, lat 18.290):", get_ambi_shift(18.290))

# Let's render the Ghumai Devi overlay with this gradient shift!
sat_img = Image.open(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_sat.png")
w, h = sat_img.size

min_lon, min_lat = 74.276, 18.284
max_lon, max_lat = 74.288, 18.295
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

def proj(lon, lat):
    x = (lon - tl_lon) / (br_lon - tl_lon) * w
    def lat_to_y(l):
        rad = math.radians(l)
        return math.log(math.tan(math.pi / 4 + rad / 2))
    y_min_m = lat_to_y(tl_lat)
    y_max_m = lat_to_y(br_lat)
    y_val_m = lat_to_y(lat)
    y = (y_min_m - y_val_m) / (y_min_m - y_max_m) * h
    return x, y

m_lon = 105822.0
m_lat = 110680.0

db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('''
    SELECT f.gat_no, f.geometry_wkt_wgs84, f.centroid_lat
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_code = '272500130317150000'
      AND f.centroid_lat BETWEEN 18.284 AND 18.295
      AND f.centroid_lon BETWEEN 74.276 AND 74.288
''')
fields = cur.fetchall()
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

im_grad = sat_img.copy()
draw = ImageDraw.Draw(im_grad)

for gat, wkt, clat in fields:
    pts = parse_wkt_rings(wkt)
    dx_m, dy_m = get_ambi_shift(clat)
    dx_deg = dx_m / m_lon
    dy_deg = dy_m / m_lat
    
    calib_pts = [(p[0] + dx_deg, p[1] + dy_deg) for p in pts]
    pix = [proj(p[0], p[1]) for p in calib_pts]
    draw.line(pix, fill=(255, 215, 0), width=3)
    cx = sum(p[0] for p in pix) / len(pix)
    cy = sum(p[1] for p in pix) / len(pix)
    draw.text((cx, cy), str(gat), fill=(255, 255, 255))

out_grad = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_gradient_overlay.png"
im_grad.save(out_grad)

# Crop central area
crop = im_grad.crop((int(w * 0.15), int(h * 0.2), int(w * 0.85), int(h * 0.8)))
crop.save(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_gradient_crop.png")
print("Saved gradient render:", out_grad)
