import math
from PIL import Image, ImageDraw
import xml.etree.ElementTree as ET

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

sat_img = Image.open(r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_sat.png")
w, h = sat_img.size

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

# Load Ambi_Budruk.kml
kml_p = r"C:\Users\Admin\Desktop\gat data\kml of baramati\New_Aligned_Baramati_Boundaries\Ambi_Budruk.kml"
tree = ET.parse(kml_p)
root = tree.getroot()
ns = {'kml': 'http://www.opengis.net/kml/2.2'}

draw_img = sat_img.copy()
draw = ImageDraw.Draw(draw_img)

drawn = 0
for pm in root.findall('.//kml:Placemark', ns):
    name = pm.find('kml:name', ns).text if pm.find('kml:name', ns) is not None else ''
    coords_el = pm.find('.//kml:coordinates', ns)
    if coords_el is None or not coords_el.text: continue
    pts = []
    for t in coords_el.text.strip().split():
        p = t.split(',')
        if len(p) >= 2:
            pts.append((float(p[0]), float(p[1])))
    if not any(min_lon <= p[0] <= max_lon and min_lat <= p[1] <= max_lat for p in pts):
        continue
    pix = [proj(p[0], p[1]) for p in pts]
    draw.line(pix, fill=(255, 215, 0), width=3)
    cx = sum(p[0] for p in pix) / len(pix)
    cy = sum(p[1] for p in pix) / len(pix)
    draw.text((cx, cy), name, fill=(255, 255, 255))
    drawn += 1

print(f"Drawn {drawn} Gats in Ghumai Devi area.")
out_p = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ghumai_devi_overlay.png"
draw_img.save(out_p)
print("Saved overlay:", out_p)
