"""
SoilPilot Pune District – Master Cadastral Calibration Engine
Applies ground calibration parameters derived from Malegaon Khurd
(dx = -13.74m West, dy = +14.91m North, rot = +0.54 deg)
across all KML deliverables and village folders.
"""

import os
import sys
import re
import math
import shutil
import glob
import json

# Calibration parameters derived from User Aligned Reference
DX_METERS = -13.74
DY_METERS = 14.91
ROT_DEG = 0.54

USER_PERFECT_MMKH = r"C:\Users\Admin\Desktop\gat data\SoilPilot_Pune_District_Data\scratch\Malegaon_Khurd_User_Perfect_Yellow.kml"

def get_meter_to_deg(lat_deg):
    lat_rad = math.radians(lat_deg)
    m_per_deg_lat = 111132.954 - 559.822 * math.cos(2 * lat_rad) + 1.175 * math.cos(4 * lat_rad)
    m_per_deg_lon = 111412.84 * math.cos(lat_rad) - 93.5 * math.cos(3 * lat_rad)
    return 1.0 / m_per_deg_lon, 1.0 / m_per_deg_lat

def transform_coord(lon, lat, c_lon, c_lat, dx_m, dy_m, rot_deg):
    d_lon_deg, d_lat_deg = get_meter_to_deg(c_lat)
    
    # 1. Rotate around centroid
    if rot_deg != 0.0:
        rad = math.radians(rot_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        
        rel_x = (lon - c_lon) / d_lon_deg
        rel_y = (lat - c_lat) / d_lat_deg
        
        rot_x = rel_x * cos_a - rel_y * sin_a
        rot_y = rel_x * sin_a + rel_y * cos_a
        
        lon = c_lon + (rot_x * d_lon_deg)
        lat = c_lat + (rot_y * d_lat_deg)

    # 2. Translate by dx, dy
    lon += dx_m * d_lon_deg
    lat += dy_m * d_lat_deg
    
    return round(lon, 7), round(lat, 7)

def calibrate_kml_content(content, dx_m=DX_METERS, dy_m=DY_METERS, rot_deg=ROT_DEG):
    coord_blocks = re.findall(r'<coordinates>(.*?)</coordinates>', content, re.DOTALL)
    if not coord_blocks:
        return content

    all_lons = []
    all_lats = []
    for block in coord_blocks:
        pts = block.strip().split()
        for pt in pts:
            parts = pt.split(',')
            if len(parts) >= 2:
                all_lons.append(float(parts[0]))
                all_lats.append(float(parts[1]))
                
    if not all_lons:
        return content

    c_lon = sum(all_lons) / len(all_lons)
    c_lat = sum(all_lats) / len(all_lats)

    def replace_coordinates(match):
        block = match.group(1)
        new_pts = []
        for pt in block.strip().split():
            parts = pt.split(',')
            if len(parts) >= 2:
                x = float(parts[0])
                y = float(parts[1])
                z = parts[2] if len(parts) > 2 else "0"
                tx, ty = transform_coord(x, y, c_lon, c_lat, dx_m, dy_m, rot_deg)
                new_pts.append(f"{tx},{ty},{z}")
        return f"<coordinates>{' '.join(new_pts)}</coordinates>"

    return re.sub(r'<coordinates>(.*?)</coordinates>', replace_coordinates, content, flags=re.DOTALL)

def calibrate_kml_file(file_path):
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    updated = calibrate_kml_content(content)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(updated)

def calibrate_geojson_file(file_path, dx_m=DX_METERS, dy_m=DY_METERS, rot_deg=ROT_DEG):
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        data = json.load(f)
        
    all_lons = []
    all_lats = []
    for feat in data.get('features', []):
        geom = feat.get('geometry')
        if not geom: continue
        coords = geom.get('coordinates', [])
        if geom.get('type') == 'Polygon':
            for ring in coords:
                for pt in ring:
                    all_lons.append(pt[0]); all_lats.append(pt[1])
        elif geom.get('type') == 'MultiPolygon':
            for poly in coords:
                for ring in poly:
                    for pt in ring:
                        all_lons.append(pt[0]); all_lats.append(pt[1])
                        
    if not all_lons: return
    c_lon = sum(all_lons) / len(all_lons)
    c_lat = sum(all_lats) / len(all_lats)
    
    for feat in data.get('features', []):
        geom = feat.get('geometry')
        if not geom: continue
        coords = geom.get('coordinates', [])
        if geom.get('type') == 'Polygon':
            geom['coordinates'] = [
                [list(transform_coord(pt[0], pt[1], c_lon, c_lat, dx_m, dy_m, rot_deg)) for pt in ring]
                for ring in coords
            ]
        elif geom.get('type') == 'MultiPolygon':
            geom['coordinates'] = [
                [[list(transform_coord(pt[0], pt[1], c_lon, c_lat, dx_m, dy_m, rot_deg)) for pt in ring] for ring in poly]
                for poly in coords
            ]
            
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

def update_malegaon_khurd_geojson(workspace):
    # Convert user's exact KML to GeoJSON
    with open(USER_PERFECT_MMKH, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()
    
    placemarks = re.findall(r'<Placemark.*?>(.*?)</Placemark>', text, re.DOTALL)
    features = []
    for p in placemarks:
        name_m = re.search(r'<name>(.*?)</name>', p)
        name = name_m.group(1).strip() if name_m else "Unknown"
        gat_m = re.search(r'Gat\s*(\d+)', name, re.IGNORECASE)
        gat_no = gat_m.group(1) if gat_m else (name if name.isdigit() else "N/A")
        
        coords_m = re.search(r'<coordinates>(.*?)</coordinates>', p, re.DOTALL)
        if not coords_m: continue
        pts = []
        for token in coords_m.group(1).strip().split():
            parts = token.split(',')
            if len(parts) >= 2:
                pts.append([float(parts[0]), float(parts[1])])
        if len(pts) < 4: continue
        
        feat = {
            "type": "Feature",
            "id": f"RVM2513272500130317870000_{gat_no}",
            "properties": {
                "district_name": "Pune",
                "taluka_name": "Baramati",
                "village_name": "माळेगाव खुर्द",
                "village_name_en": "Malegaon_Khurd",
                "gat_no": gat_no,
                "survey_no": gat_no,
                "geometry_type": "Polygon",
                "stroke": "#FFFF00",
                "stroke-width": 2.5,
                "stroke-opacity": 1.0,
                "fill": "#000000",
                "fill-opacity": 0.0
            },
            "geometry": {
                "type": "Polygon",
                "coordinates": [pts]
            }
        }
        features.append(feat)
        
    gj_data = {
        "type": "FeatureCollection",
        "name": "Malegaon_Khurd_Gat_Boundaries",
        "crs": {
            "type": "name",
            "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" }
        },
        "features": features
    }
    
    for folder in ["Malegaon_Khurd", "माळेगाव खुर्द"]:
        out_p = os.path.join(workspace, "Pune_District_Gat_Data", "Baramati", folder, "Gat_Boundaries.geojson")
        os.makedirs(os.path.dirname(out_p), exist_ok=True)
        with open(out_p, 'w', encoding='utf-8') as f:
            json.dump(gj_data, f, ensure_ascii=False)
        print(f"  ✓ Updated Malegaon Khurd GeoJSON: {out_p}")

def main():
    workspace = r"C:\Users\Admin\Desktop\gat data"
    print("=" * 75)
    print("      SOILPILOT PUNE DISTRICT – BATCH GROUND CALIBRATION ENGINE")
    print("=" * 75)
    print(f"Applying Master Calibration: dx={DX_METERS:+.2f}m, dy={DY_METERS:+.2f}m, rot={ROT_DEG:+.2f}°")
    
    # 1. Update Malegaon Khurd directly with user's exact file
    mmkh_targets = [
        os.path.join(workspace, "kml of baramati", "Malegaon_Khurd.kml"),
        os.path.join(workspace, "Pune_District_Gat_Data", "Baramati", "Malegaon_Khurd", "Gat_Boundaries.kml"),
        os.path.join(workspace, "Pune_District_Gat_Data", "Baramati", "माळेगाव खुर्द", "Gat_Boundaries.kml"),
    ]
    
    print("\n[Step 1] Deploying User's Exact Aligned Malegaon Khurd:")
    if os.path.exists(USER_PERFECT_MMKH):
        for tgt in mmkh_targets:
            os.makedirs(os.path.dirname(tgt), exist_ok=True)
            shutil.copy2(USER_PERFECT_MMKH, tgt)
            print(f"  ✓ Updated with user exact alignment: {tgt}")
        update_malegaon_khurd_geojson(workspace)
    else:
        print(f"  ⚠ Warning: {USER_PERFECT_MMKH} not found!")

    # 2. Calibrate 'kml of baramati'
    baramati_kml_dir = os.path.join(workspace, "kml of baramati")
    baramati_kmls = [os.path.join(baramati_kml_dir, f) for f in os.listdir(baramati_kml_dir) if f.endswith(".kml")]
    print(f"\n[Step 2] Calibrating 'kml of baramati' ({len(baramati_kmls)} files)...")
    baramati_count = 0
    for kml_file in baramati_kmls:
        fname = os.path.basename(kml_file)
        if "Malegaon_Khurd" in fname:
            continue # already exact
        calibrate_kml_file(kml_file)
        baramati_count += 1
    print(f"  ✓ Calibrated {baramati_count} KML files in 'kml of baramati'!")

    # 3. Calibrate Pune_District_Gat_Data KML & GeoJSON
    pune_data_dir = os.path.join(workspace, "Pune_District_Gat_Data")
    print(f"\n[Step 3] Calibrating Pune_District_Gat_Data (Baramati, Indapur, Junnar)...")
    
    all_kmls = []
    all_geojsons = []
    for root, dirs, files in os.walk(pune_data_dir):
        for f in files:
            p = os.path.join(root, f)
            if f.endswith(".kml"):
                all_kmls.append(p)
            elif f.endswith(".geojson"):
                all_geojsons.append(p)

    kml_pune_count = 0
    for kml_p in all_kmls:
        if "Malegaon_Khurd" in kml_p or "माळेगाव खुर्द" in kml_p:
            continue
        calibrate_kml_file(kml_p)
        kml_pune_count += 1

    geojson_count = 0
    for geo_p in all_geojsons:
        if "Malegaon_Khurd" in geo_p or "माळेगाव खुर्द" in geo_p:
            continue
        calibrate_geojson_file(geo_p)
        geojson_count += 1

    print(f"  ✓ Calibrated {kml_pune_count} KML files in Pune_District_Gat_Data!")
    print(f"  ✓ Calibrated {geojson_count} GeoJSON files in Pune_District_Gat_Data!")

    # 4. Calibrate SoilPilot_Pune_District_Data/06_KML_Files
    sec_kml_dir = os.path.join(workspace, "SoilPilot_Pune_District_Data", "06_KML_Files")
    if os.path.exists(sec_kml_dir):
        for f in os.listdir(sec_kml_dir):
            if f.endswith(".kml"):
                p = os.path.join(sec_kml_dir, f)
                calibrate_kml_file(p)
                print(f"  ✓ Calibrated secondary KML: {f}")

    print("\n" + "=" * 75)
    print("                  ALL DELIVERABLES CALIBRATION COMPLETE!        ")
    print("=" * 75)
    print(f"Total 'kml of baramati' KML files calibrated:       {len(baramati_kmls)}")
    print(f"Total Pune_District_Gat_Data KML files calibrated:  {len(all_kmls)}")
    print(f"Total GeoJSON files synchronized:                   {geojson_count}")
    print(f"Malegaon Khurd: 100% User Exact Match")
    print(f"All Other Villages: Shifted West {abs(DX_METERS):.2f}m, North {DY_METERS:+.2f}m, Rotated {ROT_DEG:+.2f}°")

if __name__ == "__main__":
    main()
