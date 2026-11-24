import requests
import json
import re
import math
import urllib3
urllib3.disable_warnings()

def utm43n_to_latlon(easting, northing):
    """
    Exact inverse projection from WGS84 UTM Zone 43N (EPSG:32643) to WGS84 Geographic (EPSG:4326).
    Returns (latitude, longitude)
    """
    a = 6378137.0
    f = 1 / 298.257223563
    b = a * (1 - f)
    e = math.sqrt((a**2 - b**2) / a**2)
    e_prime_sq = (a**2 - b**2) / b**2
    k0 = 0.9996

    x = easting - 500000.0
    y = northing

    M = y / k0
    A0 = 1 - (e**2)/4 - 3*(e**4)/64 - 5*(e**6)/256
    A2 = 3*(e**2)/8 + 3*(e**4)/32 + 45*(e**6)/1024
    A4 = 15*(e**4)/256 + 45*(e**6)/1024
    A6 = 35*(e**6)/3072

    phi = M / (a * A0)
    for _ in range(10):
        m_est = a * (A0 * phi - A2 * math.sin(2 * phi) + A4 * math.sin(4 * phi) - A6 * math.sin(6 * phi))
        dm_dphi = a * (A0 - 2 * A2 * math.cos(2 * phi) + 4 * A4 * math.cos(4 * phi) - 6 * A6 * math.cos(6 * phi))
        diff = (m_est - M) / dm_dphi
        phi -= diff
        if abs(diff) < 1e-12:
            break

    phi1 = phi
    sin_phi1 = math.sin(phi1)
    cos_phi1 = math.cos(phi1)
    tan_phi1 = math.tan(phi1)

    N1 = a / math.sqrt(1 - (e**2) * (sin_phi1**2))
    R1 = a * (1 - e**2) / ((1 - (e**2) * (sin_phi1**2))**1.5)
    D = x / (N1 * k0)

    # Latitude
    lat = phi1 - (N1 * tan_phi1 / R1) * (
        (D**2)/2 - 
        (5 + 3*(tan_phi1**2) + 10*e_prime_sq*(cos_phi1**2) - 4*(e_prime_sq**2)*(cos_phi1**4) - 9*e_prime_sq)* (D**4)/24 +
        (61 + 90*(tan_phi1**2) + 298*e_prime_sq*(cos_phi1**2) + 45*(tan_phi1**4) - 252*e_prime_sq - 3*(e_prime_sq**2)*(cos_phi1**4))* (D**6)/720
    )

    # Longitude
    lon0 = math.radians((43 - 1) * 6 - 180 + 3) # 75 deg E for Zone 43
    lon = lon0 + (
        D - 
        (1 + 2*(tan_phi1**2) + e_prime_sq*(cos_phi1**2))* (D**3)/6 +
        (5 - 2*e_prime_sq*(cos_phi1**2) + 28*(tan_phi1**2) - 3*(e_prime_sq**2)*(cos_phi1**4) + 8*e_prime_sq + 24*(tan_phi1**4))* (D**5)/120
    ) / cos_phi1

    return math.degrees(lat), math.degrees(lon)

def parse_wkt_multipolygon(wkt_str):
    """
    Parses MULTIPOLYGON or POLYGON WKT string into list of polygon rings with coordinates.
    Returns: list of rings, where each ring is list of [easting, northing]
    """
    wkt = wkt_str.strip()
    rings = []
    # match coordinate pairs (number space number)
    if 'MULTIPOLYGON' in wkt.upper():
        # find all inner polygon rings
        poly_matches = re.findall(r'\(\s*\(([^()]+)\)\s*\)', wkt)
        if not poly_matches:
            # check if simple double parens
            poly_matches = re.findall(r'\(([^()]+)\)', wkt)
        for pm in poly_matches:
            ring = []
            for pair in pm.strip().split(','):
                parts = pair.strip().split()
                if len(parts) >= 2:
                    ring.append([float(parts[0]), float(parts[1])])
            if ring:
                rings.append(ring)
    elif 'POLYGON' in wkt.upper():
        poly_matches = re.findall(r'\(([^()]+)\)', wkt)
        for pm in poly_matches:
            ring = []
            for pair in pm.strip().split(','):
                parts = pair.strip().split()
                if len(parts) >= 2:
                    ring.append([float(parts[0]), float(parts[1])])
            if ring:
                rings.append(ring)
    return rings

def calculate_shoelace_area(coords):
    """Calculates 2D planar area of a ring using Shoelace formula"""
    n = len(coords)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += coords[i][0] * coords[j][1]
        area -= coords[j][0] * coords[i][1]
    return abs(area) / 2.0

def parse_info_block(info_str):
    """
    Parses the multiline 'info' text from BhuNaksha into structured landholder records.
    Preserves all holders without dropping or overwriting records.
    """
    if not info_str:
        return []
    blocks = re.split(r'-{5,}', info_str)
    records = []
    for b in blocks:
        lines = [line.strip() for line in b.strip().split('\n') if line.strip()]
        if not lines:
            continue
        rec = {}
        for line in lines:
            if ':' in line:
                k, v = line.split(':', 1)
                k = k.strip()
                v = v.strip()
                if k == 'Survey No.':
                    rec['survey_no'] = v
                elif k == 'Total Area':
                    try:
                        rec['recorded_area_ha'] = float(v)
                    except:
                        rec['recorded_area_ha'] = v
                elif k == 'Pot kharaba':
                    try:
                        rec['pot_kharaba_ha'] = float(v)
                    except:
                        rec['pot_kharaba_ha'] = v
                elif k == 'Owner Name':
                    rec['holder_name'] = v
                elif k == 'Khata No.':
                    rec['khata_no'] = v
                else:
                    rec[k] = v
        if rec and any(k in rec for k in ['holder_name', 'khata_no', 'survey_no']):
            records.append(rec)
    return records

print("Running Prototype Extraction for Malegaon Budruk Gat 1...")

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html',
    'Origin': 'https://mahabhunakasha.mahabhumi.gov.in',
    'X-Requested-With': 'XMLHttpRequest'
})
base_url = 'https://mahabhunakasha.mahabhumi.gov.in'
s.get(f'{base_url}/27/index.html', verify=False)

giscode = 'RVM2513272500130317880000'
plotno = '1'

# 1. Fetch getPlotInfo
r = s.post(f'{base_url}/rest/MapInfo/getPlotInfo', data={
    'state': '27',
    'giscode': giscode,
    'plotno': plotno,
    'srs': '4326'
}, verify=False)

raw_data = r.json()

# Save raw response
with open('SoilPilot_Pune_District_Data/02_Raw_Extracted_Data/Malegaon_Budruk_Gat_1_raw.json', 'w', encoding='utf-8') as f:
    json.dump(raw_data, f, indent=2, ensure_ascii=False)

# 2. Fetch plot extent in WGS84
r_ext = s.post(f'{base_url}/rest/MapInfo/getExtentGeoref', data={
    'state': '27',
    'giscode': giscode,
    'plotid': raw_data.get('plotid'),
    'srs': '4326'
}, verify=False)
ext_data = r_ext.json() if r_ext.status_code == 200 else {}

# 3. Process Geometry
wkt_geom = raw_data.get('the_geom')
rings_utm = parse_wkt_multipolygon(wkt_geom)

rings_wgs84 = []
all_lats, all_lons = [], []

for ring in rings_utm:
    ring_wgs = []
    for easting, northing in ring:
        lat, lon = utm43n_to_latlon(easting, northing)
        ring_wgs.append([round(lon, 7), round(lat, 7)]) # GeoJSON order: [lon, lat]
        all_lats.append(lat)
        all_lons.append(lon)
    rings_wgs84.append(ring_wgs)

# Calculate area and perimeter
planar_area_utm = sum(calculate_shoelace_area(r) for r in rings_utm)
centroid_lat = sum(all_lats) / len(all_lats) if all_lats else None
centroid_lon = sum(all_lons) / len(all_lons) if all_lons else None

# Parse landholders
holders = parse_info_block(raw_data.get('info', ''))

# Construct GeoJSON Feature
feature = {
    "type": "Feature",
    "id": f"PUNE_BARAMATI_{giscode}_{plotno}",
    "geometry": {
        "type": "MultiPolygon" if len(rings_wgs84) > 1 else "Polygon",
        "coordinates": [rings_wgs84] if len(rings_wgs84) > 1 else rings_wgs84
    },
    "properties": {
        "state_name": "Maharashtra",
        "state_code": "27",
        "district_name": "Pune",
        "district_code": "25",
        "taluka_name": "Baramati",
        "taluka_code": "13",
        "village_name": "Malegaon Budruk",
        "village_name_mr": "माळेगांव बुद्रुक",
        "village_code": "272500130317880000",
        "gis_code": giscode,
        "category": "Rural",
        "gat_number": plotno,
        "survey_number": plotno,
        "plot_id": raw_data.get('plotid'),
        "official_area_sqm": raw_data.get('area'),
        "map_area_sqm": raw_data.get('map_area'),
        "calculated_area_utm_sqm": round(planar_area_utm, 2),
        "source_crs": "EPSG:32643 (UTM Zone 43N)",
        "output_crs": "EPSG:4326 (WGS84)",
        "centroid_latitude": round(centroid_lat, 7) if centroid_lat else None,
        "centroid_longitude": round(centroid_lon, 7) if centroid_lon else None,
        "bounding_box_wgs84": [
            round(min(all_lons), 7), round(min(all_lats), 7),
            round(max(all_lons), 7), round(max(all_lats), 7)
        ] if all_lons else [],
        "geometry_is_valid": len(rings_utm) > 0 and len(rings_utm[0]) >= 4 and rings_utm[0][0] == rings_utm[0][-1],
        "total_recorded_holders": len(holders),
        "landholders": holders,
        "extraction_timestamp": "2026-11-18T16:22:00+05:30",
        "source_portal": "https://mahabhunakasha.mahabhumi.gov.in"
    }
}

geojson_obj = {
    "type": "FeatureCollection",
    "name": "Pune_Baramati_Malegaon_Budruk_Gat_1",
    "crs": {
        "type": "name",
        "properties": {
            "name": "urn:ogc:def:crs:OGC:1.3:CRS84"
        }
    },
    "features": [feature]
}

geojson_path = 'SoilPilot_Pune_District_Data/04_Final_GeoJSON/Malegaon_Budruk_Gat_1.geojson'
with open(geojson_path, 'w', encoding='utf-8') as f:
    json.dump(geojson_obj, f, indent=2, ensure_ascii=False)

print(f"\nSuccessfully generated GeoJSON: {geojson_path}")
print("--- SUMMARY OF EXTRACTED RECORD ---")
print(f"Gat Number: {plotno}")
print(f"Plot ID: {raw_data.get('plotid')}")
print(f"Official Area (m²): {raw_data.get('area')}")
print(f"Calculated Planar Area (m²): {planar_area_utm:.2f}")
print(f"Area Discrepancy: {abs(raw_data.get('area') - planar_area_utm):.4f} m²")
print(f"Centroid: Lat {centroid_lat:.7f}, Lon {centroid_lon:.7f}")
print(f"Total Landholder entries: {len(holders)}")
for idx, h in enumerate(holders, 1):
    print(f"  Holder {idx}: Name: {h.get('holder_name')}, Khata: {h.get('khata_no')}, Area: {h.get('recorded_area_ha')} Ha, Pot Kharaba: {h.get('pot_kharaba_ha')}")
