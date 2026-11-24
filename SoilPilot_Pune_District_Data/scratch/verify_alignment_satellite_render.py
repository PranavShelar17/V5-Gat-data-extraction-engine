import math
import os
import io
import requests
from PIL import Image, ImageDraw
import json

def deg2num(lat_deg, lon_deg, zoom):
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile

def num2deg(xtile, ytile, zoom):
    n = 2.0 ** zoom
    lon_deg = xtile / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * ytile / n)))
    lat_deg = math.degrees(lat_rad)
    return lat_deg, lon_deg

def download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=17):
    x_min, y_min = deg2num(max_lat, min_lon, zoom)
    x_max, y_max = deg2num(min_lat, max_lon, zoom)
    
    # Ensure min < max
    x_start, x_end = min(x_min, x_max), max(x_min, x_max)
    y_start, y_end = min(y_min, y_max), max(y_min, y_max)
    
    width = (x_end - x_start + 1) * 256
    height = (y_end - y_start + 1) * 256
    
    stitched = Image.new('RGB', (width, height))
    headers = {'User-Agent': 'Mozilla/5.0'}
    
    print(f"Downloading tiles: x=[{x_start}..{x_end}], y=[{y_start}..{y_end}] (Total: {(x_end-x_start+1)*(y_end-y_start+1)} tiles)")
    
    for x in range(x_start, x_end + 1):
        for y in range(y_start, y_end + 1):
            url = f"https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={zoom}"
            try:
                r = requests.get(url, headers=headers, timeout=10)
                if r.status_code == 200:
                    tile = Image.open(io.BytesIO(r.content))
                    px = (x - x_start) * 256
                    py = (y - y_start) * 256
                    stitched.paste(tile, (px, py))
            except Exception as e:
                print(f"Tile {x},{y} error: {e}")
                
    # Top-left and bottom-right geo bounds
    tl_lat, tl_lon = num2deg(x_start, y_start, zoom)
    br_lat, br_lon = num2deg(x_end + 1, y_end + 1, zoom)
    
    return stitched, tl_lon, tl_lat, br_lon, br_lat

def project_to_pixel(lon, lat, tl_lon, tl_lat, br_lon, br_lat, w, h):
    # Spherical Mercator projection for exact tile alignment
    def lat_to_y(l):
        rad = math.radians(l)
        return math.log(math.tan(math.pi / 4 + rad / 2))
    
    x = (lon - tl_lon) / (br_lon - tl_lon) * w
    y_min = lat_to_y(tl_lat)
    y_max = lat_to_y(br_lat)
    y_val = lat_to_y(lat)
    y = (y_min - y_val) / (y_min - y_max) * h
    return x, y

def main():
    # Area around Virkar Vasti / Shiv Associates in Sawal
    min_lon, min_lat = 74.640, 18.186
    max_lon, max_lat = 74.654, 18.196
    
    zoom = 17
    img, tl_lon, tl_lat, br_lon, br_lat = download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=zoom)
    w, h = img.size
    print(f"Stitched satellite image: {w}x{h} px")
    
    # Load calibrated Sawal GeoJSON
    geojson_path = r"Pune_District_Gat_Data\Baramati\Sawal\Gat_Boundaries.geojson"
    with open(geojson_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
        
    draw = ImageDraw.Draw(img)
    
    drawn_count = 0
    for feat in data.get('features', []):
        geom = feat.get('geometry')
        if not geom: continue
        gat_no = feat['properties'].get('gat_no', '')
        
        coords = geom.get('coordinates', [])
        rings = coords if geom.get('type') == 'Polygon' else [ring for poly in coords for ring in poly]
        
        for ring in rings:
            # Check if any point is in bounds
            in_view = any(min_lon <= pt[0] <= max_lon and min_lat <= pt[1] <= max_lat for pt in ring)
            if not in_view: continue
            
            px_pts = [project_to_pixel(pt[0], pt[1], tl_lon, tl_lat, br_lon, br_lat, w, h) for pt in ring]
            if len(px_pts) >= 2:
                draw.line(px_pts, fill=(255, 215, 0), width=3) # Bright yellow
                drawn_count += 1
                
                # Draw Gat label
                cx = sum(p[0] for p in px_pts) / len(px_pts)
                cy = sum(p[1] for p in px_pts) / len(px_pts)
                if 0 <= cx < w and 0 <= cy < h:
                    draw.text((cx, cy), str(gat_no), fill=(255, 255, 255))
                    
    print(f"Drawn {drawn_count} boundary rings.")
    
    out_dir = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8"
    out_path = os.path.join(out_dir, "sawal_virkar_vasti_calibrated_alignment.png")
    img.save(out_path, format="PNG")
    print(f"Saved alignment render to: {out_path}")

if __name__ == "__main__":
    main()
