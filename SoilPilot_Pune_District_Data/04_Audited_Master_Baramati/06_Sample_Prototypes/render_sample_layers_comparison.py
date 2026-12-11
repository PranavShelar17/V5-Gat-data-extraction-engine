import os
import sys
import json
import math
from PIL import Image, ImageDraw

sys.path.insert(0, r"C:\Users\Admin\Desktop\gat data")
from SoilPilot_Pune_District_Data.scratch.verify_alignment_satellite_render import download_satellite_patch, project_to_pixel

# Coordinates around Juna Maruti Mandir Kanheri
min_lon, min_lat = 74.646, 18.148
max_lon, max_lat = 74.654, 18.156

img, tl_lon, tl_lat, br_lon, br_lat = download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=17)
w, h = img.size

# Shift parameters
m_lon = 105822.0
m_lat = 110680.0
dx_deg = 42.0 / m_lon
dy_deg = 28.0 / m_lat

draw = ImageDraw.Draw(img)

# Load Kanheri GeoJSON
geojson_p = r"Pune_District_Gat_Data\Baramati\Kanheri\Gat_Boundaries.geojson"
with open(geojson_p, 'r', encoding='utf-8') as f:
    data = json.load(f)

sample_gats = ['1', '2', '3', '4', '339', '341', '343', '344']

for feat in data['features']:
    g = str(feat['properties'].get('gat_no'))
    if g not in sample_gats:
        continue
        
    coords = feat['geometry']['coordinates'][0]
    
    # 1. Draw Original Boundary (GREY - Uncalibrated)
    px_orig = [project_to_pixel(pt[0], pt[1], tl_lon, tl_lat, br_lon, br_lat, w, h) for pt in coords]
    if len(px_orig) >= 2:
        draw.line(px_orig, fill=(160, 160, 160), width=2)
        
    # 2. Draw Corrected Boundary (YELLOW - Calibrated to Road & Bunds)
    px_corr = [project_to_pixel(pt[0] + dx_deg, pt[1] + dy_deg, tl_lon, tl_lat, br_lon, br_lat, w, h) for pt in coords]
    if len(px_corr) >= 2:
        draw.line(px_corr, fill=(255, 215, 0), width=3)
        
        cx = sum(p[0] for p in px_corr) / len(px_corr)
        cy = sum(p[1] for p in px_corr) / len(px_corr)
        if 0 <= cx < w and 0 <= cy < h:
            draw.text((cx, cy), f"Gat {g}", fill=(255, 255, 255))
            
    # 3. Draw Discrepancy Vector (RED)
    if px_orig and px_corr:
        c_orig = (sum(p[0] for p in px_orig)/len(px_orig), sum(p[1] for p in px_orig)/len(px_orig))
        c_corr = (sum(p[0] for p in px_corr)/len(px_corr), sum(p[1] for p in px_corr)/len(px_corr))
        draw.line([c_orig, c_corr], fill=(255, 50, 50), width=2)

out_dir = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8"
out_img_path = os.path.join(out_dir, "kanheri_sample_audit_comparison.png")
img.save(out_img_path, format="PNG")
print(f"Sample multi-layer audit render saved to: {out_img_path}")
