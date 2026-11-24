import os
import re
import json
import sqlite3
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

def sanitize_filename(name: str, max_len: int = 80) -> str:
    # Remove characters forbidden on Windows: \ / : * ? " < > | \n \r \t
    clean = re.sub(r'[\/\\:\*\?"<>\|\r\n\t]+', '_', name)
    clean = re.sub(r'\s+', ' ', clean).strip(' ._')
    if len(clean) > max_len:
        clean = clean[:max_len].strip(' ._')
    return clean or "Unknown_Farmer"

db_path = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Create target directories
base_dir = "SoilPilot_Pune_District_Data"
folder_gat = os.path.join(base_dir, "01_Gat_Boundaries_By_Gat_No")
folder_farmer = os.path.join(base_dir, "02_Gat_Boundaries_By_Farmer_Name")
os.makedirs(folder_gat, exist_ok=True)
os.makedirs(folder_farmer, exist_ok=True)

print("Starting generation of Gat-wise and Farmer-wise folders...")

# Fetch all fields with their village and taluka info
cur.execute('''
    SELECT 
        f.field_id, f.gat_no, f.survey_no, f.plot_id, f.area_sqm,
        f.recorded_area_ha, f.pot_kharaba_ha, f.geometry_wkt_wgs84,
        f.centroid_lat, f.centroid_lon, f.bbox_wgs84, f.is_valid_geom,
        v.village_name, v.village_code, v.giscode,
        t.taluka_name, d.district_name
    FROM fields f
    JOIN villages v ON f.village_id = v.village_id
    JOIN talukas t ON v.taluka_id = t.taluka_id
    JOIN districts d ON t.district_id = d.district_id
    ORDER BY CAST(f.gat_no AS INTEGER), f.gat_no
''')

fields = cur.fetchall()
print(f"Loaded {len(fields)} fields from database.")

excel_sheet1_rows = []
excel_sheet2_rows = []

gat_file_count = 0
farmer_file_count = 0

for idx, f in enumerate(fields, start=1):
    (field_id, gat_no, survey_no, plot_id, area_sqm, rec_area_ha, pot_kharaba_ha,
     geom_wkt, c_lat, c_lon, bbox_str, is_valid, v_name, v_code, giscode, t_name, d_name) = f

    # Fetch owners for this field
    cur.execute('''
        SELECT sub_survey_no, holder_name, khata_no, recorded_area, pot_kharaba, holder_order
        FROM field_owners
        WHERE field_id = ?
        ORDER BY holder_order
    ''', (field_id,))
    owners_rows = cur.fetchall()

    owners = []
    owner_names_all = []
    khatas_all = set()

    for ow in owners_rows:
        sub_sno, h_name, k_no, r_area, pk_area, h_order = ow
        h_name_clean = h_name.strip() if h_name else ""
        owners.append({
            "sub_survey_no": sub_sno,
            "holder_name": h_name_clean,
            "khata_no": k_no,
            "recorded_area": r_area,
            "pot_kharaba": pk_area,
            "holder_order": h_order
        })
        if h_name_clean:
            owner_names_all.append(h_name_clean)
        if k_no:
            khatas_all.add(str(k_no))

        # Add to Excel Sheet 2 (Farmer-wise mapping per Gat)
        excel_sheet2_rows.append([
            len(excel_sheet2_rows) + 1,
            gat_no,
            h_name_clean,
            str(k_no) if k_no else "",
            r_area if r_area is not None else "",
            pk_area if pk_area is not None else "",
            sub_sno if sub_sno else "",
            h_order,
            v_name,
            t_name
        ])

    # Parse WKT coordinates to GeoJSON polygon
    if not geom_wkt:
        continue

    coords_text = geom_wkt.replace("MULTIPOLYGON(((", "").replace(")))", "").strip()
    pts = []
    for p in coords_text.split(','):
        parts = p.strip().split()
        if len(parts) >= 2:
            pts.append([float(parts[0]), float(parts[1])])

    # Construct GeoJSON Feature
    feature = {
        "type": "Feature",
        "id": f"Gat_{gat_no}",
        "geometry": {
            "type": "Polygon",
            "coordinates": [pts]
        },
        "properties": {
            "gat_number": gat_no,
            "village_name": v_name,
            "taluka_name": t_name,
            "district_name": d_name,
            "gis_code": giscode,
            "area_sqm": area_sqm,
            "area_hectares": round(area_sqm / 10000.0, 4) if area_sqm else None,
            "centroid_latitude": c_lat,
            "centroid_longitude": c_lon,
            "is_valid_geometry": bool(is_valid),
            "total_farmers": len(owners),
            "farmer_names": owner_names_all,
            "khata_numbers": list(khatas_all),
            "all_landholders_records": owners
        }
    }

    geojson_doc = {
        "type": "FeatureCollection",
        "name": f"Gat_{gat_no}_Boundary",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": [feature]
    }

    # 1. Save to Folder 1: Gat_Boundaries_By_Gat_No/Gat_{gat_no}.geojson
    gat_filename = f"Gat_{gat_no}.geojson"
    gat_filepath = os.path.join(folder_gat, gat_filename)
    with open(gat_filepath, 'w', encoding='utf-8') as gf:
        json.dump(geojson_doc, gf, indent=2, ensure_ascii=False)
    gat_file_count += 1

    # 2. Save to Folder 2: Gat_Boundaries_By_Farmer_Name/
    # If there are individual farmer names (even inside comma-separated strings), create individual entries
    individual_farmers_seen = set()
    for o_record in owners:
        raw_name = o_record["holder_name"]
        # Split by comma if multiple names in one line
        split_names = [n.strip() for n in raw_name.split(',') if n.strip()]
        for indiv_name in split_names:
            if indiv_name in individual_farmers_seen:
                continue
            individual_farmers_seen.add(indiv_name)

            safe_farmer_name = sanitize_filename(indiv_name)
            farmer_filename = f"{safe_farmer_name}_Gat_{gat_no}.geojson"
            farmer_filepath = os.path.join(folder_farmer, farmer_filename)

            # Create farmer-specific GeoJSON
            farmer_feature = {
                "type": "Feature",
                "id": f"{safe_farmer_name}_Gat_{gat_no}",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [pts]
                },
                "properties": {
                    "farmer_name": indiv_name,
                    "gat_number": gat_no,
                    "khata_number": o_record.get("khata_no"),
                    "recorded_area_ha": o_record.get("recorded_area"),
                    "pot_kharaba_ha": o_record.get("pot_kharaba"),
                    "total_gat_area_sqm": area_sqm,
                    "village_name": v_name,
                    "taluka_name": t_name,
                    "district_name": d_name,
                    "centroid_latitude": c_lat,
                    "centroid_longitude": c_lon,
                    "all_co_holders_on_gat": owner_names_all
                }
            }

            farmer_geojson = {
                "type": "FeatureCollection",
                "name": f"{safe_farmer_name}_Gat_{gat_no}",
                "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
                "features": [farmer_feature]
            }

            with open(farmer_filepath, 'w', encoding='utf-8') as ff:
                json.dump(farmer_geojson, ff, indent=2, ensure_ascii=False)
            farmer_file_count += 1

    # Add to Excel Sheet 1 (Gat-wise Summary with all farmer names listed)
    all_names_joined = " | ".join(owner_names_all) if owner_names_all else "N/A"
    all_khatas_joined = ", ".join(sorted(khatas_all)) if khatas_all else "N/A"
    area_ha = round(area_sqm / 10000.0, 4) if area_sqm else None

    excel_sheet1_rows.append([
        idx,
        gat_no,
        v_name,
        t_name,
        d_name,
        area_sqm,
        area_ha,
        len(owners),
        all_names_joined,
        all_khatas_joined,
        c_lat,
        c_lon,
        "Valid" if is_valid else "Invalid"
    ])

conn.close()

print(f"Created {gat_file_count} files in {folder_gat}")
print(f"Created {farmer_file_count} files in {folder_farmer}")

# Now build the Two-Sheet Excel Workbook
wb = openpyxl.Workbook()

# Sheet 1: Gat_Boundaries_Summary
ws1 = wb.active
ws1.title = "Gat_Boundaries_Summary"

header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
header_fill_blue = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
header_fill_green = PatternFill(start_color="274E13", end_color="274E13", fill_type="solid")
thin_border = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

headers1 = [
    "Sr No", "Gat Number", "Village", "Taluka", "District",
    "Gat Area (m²)", "Gat Area (Ha)", "Total Farmers Count",
    "All Farmer Names (Recorded 7/12)", "All Khata Numbers",
    "Centroid Latitude", "Centroid Longitude", "Geometry Status"
]
ws1.append(headers1)
for col_num in range(1, len(headers1) + 1):
    cell = ws1.cell(row=1, column=col_num)
    cell.font = header_font
    cell.fill = header_fill_blue
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

for r_idx, r in enumerate(excel_sheet1_rows, start=2):
    ws1.append(r)
    for c_idx in range(1, len(headers1) + 1):
        cell = ws1.cell(row=r_idx, column=c_idx)
        cell.border = thin_border
        if c_idx in [1, 2, 6, 7, 8, 10, 11, 12, 13]:
            cell.alignment = Alignment(horizontal="center", vertical="center")
        else:
            cell.alignment = Alignment(horizontal="left", vertical="center")

# Sheet 2: Farmer_Names_Per_Gat
ws2 = wb.create_sheet(title="Farmer_Names_Per_Gat")
headers2 = [
    "Sr No", "Gat Number", "Farmer Name (शेतकऱ्याचे नाव)", "Khata Number (खाते क्र.)",
    "Recorded Area (Ha)", "Pot Kharaba (Ha)", "Sub-Survey / Division",
    "Holder Order", "Village (गाव)", "Taluka (तालुका)"
]
ws2.append(headers2)
for col_num in range(1, len(headers2) + 1):
    cell = ws2.cell(row=1, column=col_num)
    cell.font = header_font
    cell.fill = header_fill_green
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

for r_idx, r in enumerate(excel_sheet2_rows, start=2):
    ws2.append(r)
    for c_idx in range(1, len(headers2) + 1):
        cell = ws2.cell(row=r_idx, column=c_idx)
        cell.border = thin_border
        if c_idx in [1, 2, 4, 5, 6, 8]:
            cell.alignment = Alignment(horizontal="center", vertical="center")
        else:
            cell.alignment = Alignment(horizontal="left", vertical="center")

# Adjust column widths
for sheet in [ws1, ws2]:
    for col in sheet.columns:
        max_len = 0
        for cell in col[:100]: # check first 100 rows for speed
            val = str(cell.value or '')
            if len(val) > max_len:
                max_len = len(val)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        sheet.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 40)

# Save Workbook
excel_out1 = "SoilPilot_Pune_District_Data/07_Excel_Reports/Gat_Boundaries_and_Farmer_Records.xlsx"
excel_out2 = "SoilPilot_Pune_District_Data/Gat_Boundaries_and_Farmer_Records.xlsx"
wb.save(excel_out1)
wb.save(excel_out2)

print(f"Saved Two-Sheet Excel Workbook to:")
print(f"  1. {excel_out1}")
print(f"  2. {excel_out2}")
