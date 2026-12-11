import math
import numpy as np
from PIL import Image, ImageDraw
import sqlite3

# Load satellite image
sat_path = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_sat_raw.png"
sat_img = Image.open(sat_path).convert('L')
sat_arr = np.array(sat_img, dtype=float)
h, w = sat_arr.shape

# Compute gradient magnitude
gy, gx = np.gradient(sat_arr)
grad_mag = np.hypot(gx, gy)

# Load raw database geometries for Ambi Budruk
db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('''
    SELECT f.gat_no, f.geometry_wkt_wgs84
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_code = '27250013001'
      AND CAST(f.gat_no AS INTEGER) BETWEEN 185 AND 215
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

min_lon, min_lat = 74.270, 18.275
max_lon, max_lat = 74.279, 18.283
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

# Center of this cluster
c_lon, c_lat = 74.274, 18.279

# Extract boundary segments
all_segments = []
for gat, wkt in raw_fields:
    pts = parse_wkt_rings(wkt)
    for i in range(len(pts) - 1):
        p1, p2 = pts[i], pts[i+1]
        dist_pts = math.hypot((p2[0]-p1[0])*m_lon, (p2[1]-p1[1])*m_lat)
        num_samples = max(2, int(dist_pts / 1.5))
        for step in range(num_samples):
            f = step / float(num_samples)
            all_segments.append((p1[0] + f*(p2[0]-p1[0]), p1[1] + f*(p2[1]-p1[1])))

print(f"Sampled {len(all_segments):,} boundary points in Ambi Budruk.")

# Test fine grid: dx, dy, and rotation
best_score = -1.0
best_params = None

for rot_deg in [-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5]:
    rot_rad = math.radians(rot_deg)
    cos_r = math.cos(rot_rad)
    sin_r = math.sin(rot_rad)
    
    for dx_m in range(-6, 4, 1):
        dx_deg = dx_m / m_lon
        for dy_m in range(48, 58, 1):
            dy_deg = dy_m / m_lat
            
            vals = []
            for lon, lat in all_segments:
                # Rotate around center
                rel_x = (lon - c_lon) * m_lon
                rel_y = (lat - c_lat) * m_lat
                rot_x = rel_x * cos_r - rel_y * sin_r
                rot_y = rel_x * sin_r + rel_y * cos_r
                new_lon = c_lon + (rot_x + dx_m) / m_lon
                new_lat = c_lat + (rot_y + dy_m) / m_lat
                
                px, py = proj(new_lon, new_lat)
                ix, iy = int(px), int(py)
                if 1 <= ix < w - 1 and 1 <= iy < h - 1:
                    vals.append(grad_mag[iy, ix])
                    
            if vals:
                score = np.mean(vals)
                if score > best_score:
                    best_score = score
                    best_params = (dx_m, dy_m, rot_deg)

print(f"OPTIMAL FINE-TUNED ROTATION & SHIFT:")
print(f"  dx = {best_params[0]:+d}m, dy = {best_params[1]:+d}m, rot = {best_params[2]:+.1f}° (Score: {best_score:.2f})")
