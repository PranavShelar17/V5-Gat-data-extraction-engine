import math
from PIL import Image, ImageDraw
import sqlite3

# Load Gopal Baug satellite image
sat_img = Image.open(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_sat.png")
w, h = sat_img.size

min_lon, min_lat = 74.274, 18.269
max_lon, max_lat = 74.288, 18.280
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
lon_c = 74.280
lat_c = 18.280

A = [-2.15000000e+01, -2.47363219e-02, -5.31473883e-03]
B = [ 2.75,        -0.0648981,  -0.00531474]

def get_exact_ambi_shift(lon, lat):
    xm = (lon - lon_c) * m_lon
    ym = (lat - lat_c) * m_lat
    dx = A[0] + A[1] * xm + A[2] * ym
    dy = B[0] + B[1] * xm + B[2] * ym
    return dx, dy

db_path = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\03_Processed_GIS\soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute('''
    SELECT f.gat_no, f.geometry_wkt_wgs84, f.centroid_lon, f.centroid_lat
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    WHERE v.village_code = '272500130317150000'
      AND f.centroid_lat BETWEEN 18.269 AND 18.280
      AND f.centroid_lon BETWEEN 74.274 AND 74.288
''')
fields = cur.fetchall()
conn.close()

def parse_wkt_rings(geom_wkt):
    clean = geom_wkt.replace("MULTIPOLYGON(((", "").replace("POLYGON((", "").replace(")))", "").replace("))", "").strip()
    pts = []
    for token in clean.split(','):
        p = token.strip().split()
        if len(p) >= 2:
            try: pts.append((float(p[0]), float(p[1])))
            except ValueError: pass
    return pts

im_out = sat_img.copy()
draw = ImageDraw.Draw(im_out)

for gat, wkt, clon, clat in fields:
    pts = parse_wkt_rings(wkt)
    dx_m, dy_m = get_exact_ambi_shift(clon, clat)
    dx_deg = dx_m / m_lon
    dy_deg = dy_m / m_lat
    calib_pts = [(p[0] + dx_deg, p[1] + dy_deg) for p in pts]
    pix = [proj(p[0], p[1]) for p in calib_pts]
    draw.line(pix, fill=(255, 220, 0), width=3)
    cx = sum(p[0] for p in pix) / len(pix)
    cy = sum(p[1] for p in pix) / len(pix)
    if 50 < cx < w - 50 and 50 < cy < h - 50:
        draw.text((cx, cy), str(gat), fill=(255, 255, 255))

# Add landmarks
# Gopal Baug: approx 74.279, 18.277
gx, gy = proj(74.2785, 18.2772)
draw.ellipse([(gx-8, gy-8), (gx+8, gy+8)], fill=(0, 200, 100), outline=(255, 255, 255))
draw.text((gx+12, gy-6), "Gopal Baug", fill=(255, 255, 255))

out_p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_calibrated_view.png"
im_out.save(out_p)

# Crop to exact area of user's screenshot
crop = im_out.crop((int(w * 0.1), int(h * 0.15), int(w * 0.9), int(h * 0.85)))
out_crop = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\gopal_baug_calibrated_crop.png"
crop.save(out_crop)
print("Saved Gopal Baug calibrated crop:", out_crop)
