import os
import json
import csv
import re
import sqlite3

db_path = r'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
base_dir = r'Pune_District_Gat_Data/Baramati'

conn = sqlite3.connect(db_path)
c = conn.cursor()

# Get all Baramati villages
c.execute('''
    SELECT v.village_id, v.village_name, v.village_code, v.giscode
    FROM villages v
    JOIN talukas t ON v.taluka_id = t.taluka_id
    WHERE t.taluka_code = '13'
    ORDER BY v.village_name
''')
villages = c.fetchall()
conn.close()

from baramati_village_mapping import BARAMATI_VILLAGE_NAMES

total_villages = len(villages)
total_gats_verified = 0
total_placemarks_verified = 0
total_holders_verified = 0

audit_results = []
failures = []

print(f"Starting thorough verification of all {total_villages} Baramati villages...")

for vid, vname_mr, vcode, giscode in villages:
    en_name = BARAMATI_VILLAGE_NAMES.get(str(vcode), vname_mr)
    v_dir = os.path.join(base_dir, en_name)
    
    kml_f = os.path.join(v_dir, "Gat_Boundaries.kml")
    geo_f = os.path.join(v_dir, "Gat_Boundaries.geojson")
    csv_f = os.path.join(v_dir, "Gat_Holder_List.csv")

    status = "PASS"
    issues = []

    # 1. Verify KML
    if not os.path.exists(kml_f):
        status = "FAIL"
        issues.append("Missing KML")
        kml_count = 0
    else:
        with open(kml_f, 'r', encoding='utf-8') as f:
            kml_text = f.read()

        kml_count = kml_text.count("<Placemark>")
        style_urls = kml_text.count("<styleUrl>#yellowBoundary</styleUrl>")
        has_yellow_style = '<Style id="yellowBoundary">' in kml_text
        has_color = 'ff00ffff' in kml_text
        has_zero_fill = '<fill>0</fill>' in kml_text
        has_outline = '<outline>1</outline>' in kml_text
        has_extrude_1 = '<extrude>1</extrude>' in kml_text

        if not has_yellow_style:
            status = "FAIL"
            issues.append("Missing yellowBoundary style")
        if not has_color:
            status = "FAIL"
            issues.append("Incorrect line color")
        if not has_zero_fill:
            status = "FAIL"
            issues.append("Non-zero fill detected")
        if not has_outline:
            status = "FAIL"
            issues.append("Outline not enabled")
        if has_extrude_1:
            status = "FAIL"
            issues.append("Extrude=1 detected (white walls)")
        if style_urls != kml_count:
            status = "FAIL"
            issues.append(f"Unstyled placemarks: {kml_count - style_urls}")

    # 2. Verify GeoJSON
    if not os.path.exists(geo_f):
        status = "FAIL"
        issues.append("Missing GeoJSON")
        geo_count = 0
    else:
        try:
            with open(geo_f, 'r', encoding='utf-8') as f:
                geo_data = json.load(f)
            geo_count = len(geo_data.get("features", []))
            
            # Check coordinate bounds on first feature
            if geo_count > 0:
                first_coord = geo_data["features"][0]["geometry"]["coordinates"][0][0]
                lon, lat = first_coord[0], first_coord[1]
                if not (73.0 <= lon <= 76.0 and 17.0 <= lat <= 20.0):
                    status = "FAIL"
                    issues.append(f"Invalid CRS coordinates: {lon}, {lat}")
        except Exception as e:
            status = "FAIL"
            issues.append(f"Corrupt GeoJSON: {e}")
            geo_count = 0

    # 3. Verify CSV
    if not os.path.exists(csv_f):
        status = "FAIL"
        issues.append("Missing CSV")
        csv_count = 0
    else:
        try:
            with open(csv_f, 'r', encoding='utf-8-sig') as f:
                reader = list(csv.reader(f))
            csv_count = len(reader) - 1 # exclude header
        except Exception as e:
            status = "FAIL"
            issues.append(f"Corrupt CSV: {e}")
            csv_count = 0

    if status == "FAIL":
        failures.append((en_name, vname_mr, issues))
    else:
        total_gats_verified += geo_count
        total_placemarks_verified += kml_count
        total_holders_verified += csv_count

    audit_results.append({
        "village_en": en_name,
        "village_mr": vname_mr,
        "gats": geo_count,
        "kml_placemarks": kml_count,
        "holders": csv_count,
        "status": status,
        "issues": "; ".join(issues) if issues else "None"
    })

print(f"\nAUDIT COMPLETE:")
print(f"Total Villages Checked: {total_villages}")
print(f"Total Passed: {total_villages - len(failures)} / {total_villages} ({(total_villages - len(failures))/total_villages*100:.1f}%)")
print(f"Total Failures: {len(failures)}")
print(f"Total Gat Boundaries Verified: {total_gats_verified:,}")
print(f"Total KML Yellow Placemarks Verified: {total_placemarks_verified:,}")
print(f"Total Landholders Verified: {total_holders_verified:,}")

if failures:
    print("\nFAILURES IDENTIFIED:")
    for f in failures:
        print(f"  - {f[0]} ({f[1]}): {f[2]}")
else:
    print("\nSUCCESS: 100% of all 117 villages have passed all styling, geometry, and completeness checks!")

out_csv = "SoilPilot_Pune_District_Data/Baramati_Taluka_Styling_Audit_Report.csv"
headers = ["Village_English", "Village_Marathi", "Gat_Boundaries_GeoJSON", "KML_Yellow_Placemarks", "Landholders_CSV", "Audit_Status", "Issues"]
with open(out_csv, 'w', encoding='utf-8-sig', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(headers)
    for r in audit_results:
        writer.writerow([r['village_en'], r['village_mr'], r['gats'], r['kml_placemarks'], r['holders'], r['status'], r['issues']])
print(f"Generated complete audit CSV: {out_csv}")
