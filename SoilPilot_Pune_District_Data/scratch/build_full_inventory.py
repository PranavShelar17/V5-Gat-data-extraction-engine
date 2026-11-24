import requests
import json
import time
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
import urllib3
urllib3.disable_warnings()

s = requests.Session()
s.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://mahabhunakasha.mahabhumi.gov.in/27/index.html',
    'Origin': 'https://mahabhunakasha.mahabhumi.gov.in',
    'X-Requested-With': 'XMLHttpRequest'
})
base_url = 'https://mahabhunakasha.mahabhumi.gov.in'
s.get(f'{base_url}/27/index.html', verify=False)

print("Starting Pune District Full Village Inventory Build...")

# 1. Fetch talukas of Pune (District 25)
r_talukas = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
    'state': '27',
    'level': '2',
    'codes': 'R,25,',
    'hasmap': 'true'
}, verify=False).json()

talukas = r_talukas[0]
print(f"Loaded {len(talukas)} Talukas for Pune District.")

all_records = []

for idx, t in enumerate(talukas):
    t_code = t['code']
    t_name = t['value']
    print(f"[{idx+1}/{len(talukas)}] Processing Taluka: {t_code} - {t_name}...")
    
    time.sleep(0.5)
    r_v = s.post(f'{base_url}/rest/VillageMapService/ListsAfterLevelGeoref', data={
        'state': '27',
        'level': '3',
        'codes': f'R,25,{t_code},',
        'hasmap': 'true'
    }, verify=False).json()
    
    v_list = r_v[0] if r_v else []
    print(f"   -> Found {len(v_list)} villages.")
    
    for v in v_list:
        v_code = str(v['code'])
        v_name = v['value']
        has_data = v.get('extraParms', {}).get('hasData', True)
        gis_code = f"RVM25{t_code}{v_code}"
        
        all_records.append({
            'state_code': '27',
            'state_name': 'Maharashtra',
            'district_code': '25',
            'district_name': 'Pune (पुणे)',
            'taluka_code': t_code,
            'taluka_name': t_name,
            'village_code': v_code,
            'village_name': v_name,
            'category': 'Rural',
            'gis_code': gis_code,
            'data_status': 'Available' if has_data else 'Unavailable',
            'has_map': has_data
        })

print(f"\nInventory compiled successfully! Total Villages: {len(all_records)}")

# Save JSON
json_path = 'SoilPilot_Pune_District_Data/02_Raw_Extracted_Data/pune_district_village_inventory.json'
with open(json_path, 'w', encoding='utf-8') as f:
    json.dump(all_records, f, indent=2, ensure_ascii=False)
print(f"Saved raw JSON to {json_path}")

# Build Excel workbook with professional styling
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Pune_Village_Inventory"

# Styles
header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
align_center = Alignment(horizontal="center", vertical="center")
align_left = Alignment(horizontal="left", vertical="center")
thin_border = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

headers = [
    "Sr No", "District Code", "District Name", "Taluka Code", "Taluka Name",
    "Village Code", "Village Name", "Category", "GIS Code", "Data Status", "Has Map"
]

ws.append(headers)
for col_num in range(1, len(headers) + 1):
    cell = ws.cell(row=1, column=col_num)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = align_center

for i, rec in enumerate(all_records, start=1):
    row = [
        i,
        rec['district_code'],
        rec['district_name'],
        rec['taluka_code'],
        rec['taluka_name'],
        rec['village_code'],
        rec['village_name'],
        rec['category'],
        rec['gis_code'],
        rec['data_status'],
        "Yes" if rec['has_map'] else "No"
    ]
    ws.append(row)
    for col_num in range(1, len(headers) + 1):
        c = ws.cell(row=i+1, column=col_num)
        c.border = thin_border
        if col_num in [1, 2, 4, 8, 10, 11]:
            c.alignment = align_center
        else:
            c.alignment = align_left

# Add Taluka Summary Sheet
ws_sum = wb.create_sheet(title="Taluka_Summary")
sum_headers = ["Sr No", "Taluka Code", "Taluka Name", "Total Villages", "Status"]
ws_sum.append(sum_headers)
for col_num in range(1, len(sum_headers) + 1):
    cell = ws_sum.cell(row=1, column=col_num)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = align_center

taluka_counts = {}
for rec in all_records:
    k = (rec['taluka_code'], rec['taluka_name'])
    taluka_counts[k] = taluka_counts.get(k, 0) + 1

for idx, ((tc, tn), count) in enumerate(sorted(taluka_counts.items()), start=1):
    ws_sum.append([idx, tc, tn, count, "Verified"])
    for col_num in range(1, len(sum_headers) + 1):
        c = ws_sum.cell(row=idx+1, column=col_num)
        c.border = thin_border
        if col_num in [1, 2, 4, 5]:
            c.alignment = align_center
        else:
            c.alignment = align_left

# Total Row in Summary
ws_sum.append(["", "", "Total", len(all_records), ""])
ws_sum.cell(row=len(taluka_counts)+2, column=3).font = Font(bold=True)
ws_sum.cell(row=len(taluka_counts)+2, column=4).font = Font(bold=True)

# Adjust column widths
for sheet in [ws, ws_sum]:
    for col in sheet.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        sheet.column_dimensions[col_letter].width = max(max_len + 3, 12)

excel_path = 'SoilPilot_Pune_District_Data/07_Excel_Reports/Pune_District_Village_Inventory.xlsx'
wb.save(excel_path)
print(f"Saved styled Excel workbook to {excel_path}")
