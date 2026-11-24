"""
SoilPilot – Ground Alignment & Cadastral Calibration Engine
Applies rigid affine transformation (Shift dx/dy in meters + Rotation)
to align BhuNaksha cadastral boundaries with satellite ground reality.
"""

import os
import sys
import re
import math
import json
import argparse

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
        
        # Convert offset to meters relative to centroid
        rel_x = (lon - c_lon) / d_lon_deg
        rel_y = (lat - c_lat) / d_lat_deg
        
        rot_x = rel_x * cos_a - rel_y * sin_a
        rot_y = rel_x * sin_a + rel_y * cos_a
        
        lon = c_lon + (rot_x * d_lon_deg)
        lat = c_lat + (rot_y * d_lat_deg)

    # 2. Translate by dx, dy (in meters)
    lon += dx_m * d_lon_deg
    lat += dy_m * d_lat_deg
    
    return round(lon, 7), round(lat, 7)

def calibrate_kml_file(kml_path, dx_m, dy_m, rot_deg=0.0, output_path=None):
    if not os.path.exists(kml_path):
        raise FileNotFoundError(f"KML file not found: {kml_path}")
        
    with open(kml_path, 'r', encoding='utf-8') as f:
        content = f.read()

    # Find all coordinates blocks
    coord_blocks = re.findall(r'<coordinates>(.*?)</coordinates>', content, re.DOTALL)
    if not coord_blocks:
        print("No coordinates found in KML!")
        return

    # Compute centroid of all coordinates for rotation center
    all_lons = []
    all_lats = []
    for block in coord_blocks:
        pts = block.strip().split()
        for pt in pts:
            parts = pt.split(',')
            if len(parts) >= 2:
                all_lons.append(float(parts[0]))
                all_lats.append(float(parts[1]))
                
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

    updated_content = re.sub(r'<coordinates>(.*?)</coordinates>', replace_coordinates, content, flags=re.DOTALL)

    out_file = output_path or kml_path
    with open(out_file, 'w', encoding='utf-8') as f:
        f.write(updated_content)

    print(f"Calibrated KML saved to: {out_file}")
    print(f"Applied: Shift East/West = {dx_m:+.1f} m, Shift North/South = {dy_m:+.1f} m, Rotation = {rot_deg:+.2f}°")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Calibrate Cadastral KML with Satellite Alignment")
    parser.add_argument("kml", help="Path to KML file")
    parser.add_argument("--dx", type=float, default=0.0, help="Shift East (+) or West (-) in meters")
    parser.add_argument("--dy", type=float, default=0.0, help="Shift North (+) or South (-) in meters")
    parser.add_argument("--rot", type=float, default=0.0, help="Rotation angle in degrees (clockwise positive)")
    parser.add_argument("--out", help="Optional output path")
    args = parser.parse_args()

    calibrate_kml_file(args.kml, args.dx, args.dy, args.rot, args.out)
