import sqlite3
import json
import os
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

db_path = 'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Query all fields with their owners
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

fields_rows = cur.fetchall()

geojson_features = []
kml_placemarks = []
excel_rows = []

for idx, row in enumerate(fields_rows, start=1):
    (field_id, gat_no, survey_no, plot_id, area_sqm, rec_area_ha, pot_kharaba_ha,
     geom_wkt, c_lat, c_lon, bbox_str, is_valid, v_name, v_code, giscode, t_name, d_name) = row

    # Query owners
    cur.execute('''
        SELECT sub_survey_no, holder_name, khata_no, recorded_area, pot_kharaba
        FROM field_owners
        WHERE field_id = ?
        ORDER BY holder_order
    ''', (field_id,))
    owners = []
    for ow in cur.fetchall():
        owners.append({
            "sub_survey_no": ow[0],
            "holder_name": ow[1],
            "khata_no": ow[2],
            "recorded_area": ow[3],
            "pot_kharaba": ow[4]
        })

    # Parse WKT MULTIPOLYGON coordinates
    # MULTIPOLYGON(((lon lat, lon lat, ...)))
    coords_text = geom_wkt.replace("MULTIPOLYGON(((", "").replace(")))", "").strip()
    pts = []
    kml_coords_list = []
    for p in coords_text.split(','):
        parts = p.strip().split()
        if len(parts) >= 2:
            lon_f = float(parts[0])
            lat_f = float(parts[1])
            pts.append([lon_f, lat_f])
            kml_coords_list.append(f"{lon_f},{lat_f},0")

    # GeoJSON Feature
    feat = {
        "type": "Feature",
        "id": f"PUNE_BARAMATI_MALEGAON_BUDRUK_GAT_{gat_no}",
        "geometry": {
            "type": "Polygon",
            "coordinates": [pts]
        },
        "properties": {
            "district": "Pune",
            "taluka": "Baramati",
            "village": "Malegaon Budruk",
            "village_mr": v_name,
            "village_code": v_code,
            "giscode": giscode,
            "gat_number": gat_no,
            "plot_id": plot_id,
            "area_sqm": area_sqm,
            "centroid_latitude": c_lat,
            "centroid_longitude": c_lon,
            "geometry_is_valid": bool(is_valid),
            "total_holders": len(owners),
            "landholders": owners
        }
    }
    geojson_features.append(feat)

    # KML Placemark
    holder_names_str = "<br/>".join([f"• {o['holder_name']} (Khata: {o['khata_no']}, Area: {o['recorded_area']} Ha)" for o in owners[:5]])
    if len(owners) > 5:
        holder_names_str += f"<br/>...and {len(owners) - 5} more co-holders"

    kml_coords_str = " ".join(kml_coords_list)
    placemark = f"""
    <Placemark>
      <name>Gat No. {gat_no} ({v_name})</name>
      <description><![CDATA[
        <b>Village:</b> {v_name} ({t_name}, {d_name})<br/>
        <b>Gat / Survey No:</b> {gat_no}<br/>
        <b>Area:</b> {area_sqm} m²<br/>
        <b>Total Recorded Holders:</b> {len(owners)}<br/>
        <b>Landholders:</b><br/>
        {holder_names_str}
      ]]></description>
      <Polygon>
        <extrude>1</extrude>
        <altitudeMode>clampToGround</altitudeMode>
        <outerBoundaryIs>
          <LinearRing>
            <coordinates>{kml_coords_str}</coordinates>
          </LinearRing>
        </outerBoundaryIs>
      </Polygon>
    </Placemark>"""
    kml_placemarks.append(placemark)

    # Excel Row
    primary_h = owners[0]['holder_name'] if owners else 'N/A'
    primary_k = owners[0]['khata_no'] if owners else 'N/A'
    primary_a = owners[0]['recorded_area'] if owners else 'N/A'
    excel_rows.append([
        idx, "Pune", t_name, "Malegaon Budruk (माळेगांव बुद्रुक)", gat_no,
        area_sqm, primary_a, primary_k, primary_h, len(owners),
        c_lat, c_lon, "Valid" if is_valid else "Invalid"
    ])

conn.close()

# Save Final GeoJSON
final_geojson = {
    "type": "FeatureCollection",
    "name": "Pune_Baramati_Malegaon_Budruk_Sample_Gat_Boundaries",
    "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
    "features": geojson_features
}
geojson_file = "SoilPilot_Pune_District_Data/04_Final_GeoJSON/Malegaon_Budruk_Sample_Gats.geojson"
with open(geojson_file, 'w', encoding='utf-8') as f:
    json.dump(final_geojson, f, indent=2, ensure_ascii=False)
print(f"Saved clean GeoJSON: {geojson_file}")

# Save Final KML
kml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>SoilPilot - Malegaon Budruk Gat Boundaries</name>
    <description>Pune District Cadastral Boundaries Extracted for SoilPilot Digital Soil Mapping</description>
    <Style id="gatPolyStyle">
      <LineStyle>
        <color>ff0000ff</color>
        <width>2</width>
      </LineStyle>
      <PolyStyle>
        <color>4d00ff00</color>
      </PolyStyle>
    </Style>
    {''.join(kml_placemarks)}
  </Document>
</kml>"""
kml_file = "SoilPilot_Pune_District_Data/06_KML_Files/Malegaon_Budruk_Sample_Gats.kml"
with open(kml_file, 'w', encoding='utf-8') as f:
    f.write(kml_content)
print(f"Saved clean KML: {kml_file}")

# Save Clean Excel Report
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Cadastral_Records"

header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
thin_border = Border(
    left=Side(style='thin', color='D9D9D9'),
    right=Side(style='thin', color='D9D9D9'),
    top=Side(style='thin', color='D9D9D9'),
    bottom=Side(style='thin', color='D9D9D9')
)

headers = [
    "Sr No", "District", "Taluka", "Village", "Gat Number",
    "Calculated Area (m²)", "7/12 Area (Ha)", "Primary Khata No",
    "Primary Recorded Holder", "Total Co-Holders",
    "Centroid Latitude", "Centroid Longitude", "Geometry Status"
]
ws.append(headers)
for col_num in range(1, len(headers) + 1):
    cell = ws.cell(row=1, column=col_num)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = Alignment(horizontal="center", vertical="center")

for r_idx, row in enumerate(excel_rows, start=2):
    ws.append(row)
    for c_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=r_idx, column=c_idx)
        cell.border = thin_border
        if c_idx in [1, 5, 7, 8, 10, 11, 12, 13]:
            cell.alignment = Alignment(horizontal="center", vertical="center")
        else:
            cell.alignment = Alignment(horizontal="left", vertical="center")

for col in ws.columns:
    max_len = max(len(str(cell.value or '')) for cell in col)
    col_letter = openpyxl.utils.get_column_letter(col[0].column)
    ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

excel_file = "SoilPilot_Pune_District_Data/07_Excel_Reports/Malegaon_Budruk_Cadastral_Records.xlsx"
wb.save(excel_file)
print(f"Saved clean Excel: {excel_file}")

# Clean up temporary files with underscores if present
for d, _, files in os.walk("SoilPilot_Pune_District_Data"):
    for f in files:
        if f.startswith("______"):
            os.remove(os.path.join(d, f))
            print(f"Cleaned up temporary file: {f}")
