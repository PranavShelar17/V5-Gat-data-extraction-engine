import math
import os
import io
import requests
from PIL import Image, ImageDraw, ImageFont
import xml.etree.ElementTree as ET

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
    
    x_start, x_end = min(x_min, x_max), max(x_min, x_max)
    y_start, y_end = min(y_min, y_max), max(y_min, y_max)
    
    width = (x_end - x_start + 1) * 256
    height = (y_end - y_start + 1) * 256
    
    stitched = Image.new('RGB', (width, height))
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    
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
                
    tl_lat, tl_lon = num2deg(x_start, y_start, zoom)
    br_lat, br_lon = num2deg(x_end + 1, y_end + 1, zoom)
    
    return stitched, tl_lon, tl_lat, br_lon, br_lat

def project_to_pixel(lon, lat, tl_lon, tl_lat, br_lon, br_lat, w, h):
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
    # Ambi Budruk around Hotel Yashoda / Gats 192-205
    min_lon, min_lat = 74.268, 18.272
    max_lon, max_lat = 74.282, 18.285
    
    zoom = 17
    img, tl_lon, tl_lat, br_lon, br_lat = download_satellite_patch(min_lon, min_lat, max_lon, max_lat, zoom=zoom)
    w, h = img.size
    print(f"Stitched satellite image: {w}x{h} px")
    
    # Load current Ambi_Budruk.kml
    kml_path = r"C:\Users\Admin\Desktop\gat data\kml of baramati\New_Aligned_Baramati_Boundaries\Ambi_Budruk.kml"
    tree = ET.parse(kml_path)
    root = tree.getroot()
    ns = {'kml': 'http://www.opengis.net/kml/2.2'}
    
    img_draw = img.copy()
    draw = ImageDraw.Draw(img_draw)
    
    drawn = 0
    for pm in root.findall('.//kml:Placemark', ns):
        name = pm.find('kml:name', ns).text if pm.find('kml:name', ns) is not None else ''
        coords_el = pm.find('.//kml:coordinates', ns)
        if coords_el is None or not coords_el.text:
            continue
        pts = []
        for t in coords_el.text.strip().split():
            parts = t.split(',')
            if len(parts) >= 2:
                pts.append((float(parts[0]), float(parts[1])))
                
        # Check if any in bounds
        if not any(min_lon <= p[0] <= max_lon and min_lat <= p[1] <= max_lat for p in pts):
            continue
            
        pix_pts = [project_to_pixel(p[0], p[1], tl_lon, tl_lat, br_lon, br_lat, w, h) for p in pts]
        draw.line(pix_pts, fill=(255, 215, 0), width=3)
        
        # Draw Gat name
        cx = sum(p[0] for p in pix_pts) / len(pix_pts)
        cy = sum(p[1] for p in pix_pts) / len(pix_pts)
        draw.text((cx, cy), name, fill=(255, 255, 255))
        drawn += 1
        
    print(f"Drawn {drawn} Gats on satellite imagery.")
    out_path = r"C:\Users\Admin\.gemini\antigravity\brain\7ed02b22-a975-4d58-9b44-0787bc7fe9c8\ambi_budruk_current_overlay.png"
    img_draw.save(out_path)
    print("Saved overlay:", out_path)

if __name__ == "__main__":
    main()
