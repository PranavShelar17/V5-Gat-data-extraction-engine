"""
SoilPilot – Full Village Cadastral Extraction Engine
Village: Malegaon Budruk (Baramati Taluka, Pune District)
GIS Code: RVM2513272500130317880000
Total Plots: 651
"""

import os
import sys
import time
import json
import sqlite3
import logging
from datetime import datetime
from extraction_engine import BhuNakshaExtractor, GeodeticTransformer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("SoilPilot_Pune_District_Data/09_Extraction_Logs/malegaon_full_extraction.log", encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("FullVillageExtractor")

def run_full_village_extraction(giscode="RVM2513272500130317880000", delay=0.35):
    extractor = BhuNakshaExtractor(request_delay=delay)
    db_path = extractor.db_path
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute("SELECT village_id, village_name, taluka_id FROM villages WHERE giscode = ?", (giscode,))
    v_row = cur.fetchone()
    if not v_row:
        logger.error(f"Village {giscode} not found in database!")
        conn.close()
        return
    village_id, village_name, taluka_id = v_row

    cur.execute("SELECT taluka_name FROM talukas WHERE taluka_id = ?", (taluka_id,))
    taluka_name = cur.fetchone()[0]

    # Get already extracted plots from DB
    cur.execute("SELECT gat_no FROM fields WHERE village_id = ?", (village_id,))
    extracted_gats = set(str(r[0]) for r in cur.fetchall())
    logger.info(f"Already extracted plots in DB: {len(extracted_gats)}")

    # Fetch all plot numbers
    all_plots = extractor.get_village_plot_list(giscode)
    total_plots = len(all_plots)
    logger.info(f"Total plots in {village_name}: {total_plots}")

    remaining_plots = [p for p in all_plots if str(p) not in extracted_gats]
    logger.info(f"Remaining plots to extract: {len(remaining_plots)}")

    failed_plots = []
    success_count = len(extracted_gats)

    for idx, plotno in enumerate(remaining_plots, start=1):
        raw = extractor.get_plot_record(giscode, plotno)
        if not raw or not raw.get('the_geom'):
            logger.warning(f"[{idx}/{len(remaining_plots)}] Plot {plotno}: No geometry")
            failed_plots.append(plotno)
            cur.execute("INSERT INTO extraction_logs (giscode, record_id, status, error_message) VALUES (?, ?, ?, ?)",
                        (giscode, str(plotno), 'FAILED', 'Missing geometry'))
            conn.commit()
            continue

        rings_utm = extractor.parse_wkt_geometry(raw.get('the_geom'))
        calc_area, c_lat, c_lon, bbox, rings_wgs84 = extractor.compute_polygon_metrics(rings_utm)
        holders = extractor.parse_landholders(raw.get('info', ''))
        is_valid = len(rings_utm) > 0 and len(rings_utm[0]) >= 4 and rings_utm[0][0] == rings_utm[0][-1]

        wkt_wgs84 = f"MULTIPOLYGON((({','.join(f'{pt[0]} {pt[1]}' for pt in rings_wgs84[0])})))" if rings_wgs84 else None
        bbox_str = json.dumps([round(b, 7) for b in bbox])

        try:
            cur.execute('''
                INSERT OR REPLACE INTO fields (
                    village_id, gat_no, survey_no, plot_id, area_sqm,
                    recorded_area_ha, pot_kharaba_ha, source_crs,
                    geometry_wkt_wgs84, centroid_lat, centroid_lon,
                    bbox_wgs84, is_valid_geom, extraction_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                village_id, str(plotno), str(plotno), raw.get('plotid'),
                raw.get('area'),
                holders[0].get('recorded_area') if holders else None,
                holders[0].get('pot_kharaba') if holders else None,
                'EPSG:32643', wkt_wgs84,
                round(c_lat, 7) if c_lat else None,
                round(c_lon, 7) if c_lon else None,
                bbox_str, 1 if is_valid else 0,
                datetime.now().isoformat()
            ))
            field_id = cur.lastrowid

            cur.execute("DELETE FROM field_owners WHERE field_id = ?", (field_id,))
            for o_idx, h in enumerate(holders, start=1):
                cur.execute('''
                    INSERT INTO field_owners (
                        field_id, sub_survey_no, holder_name, khata_no,
                        recorded_area, pot_kharaba, holder_order, extraction_date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    field_id, h.get('sub_survey_no'), h.get('holder_name'),
                    str(h.get('khata_no')), h.get('recorded_area'),
                    h.get('pot_kharaba'), o_idx, datetime.now().isoformat()
                ))

            cur.execute("INSERT INTO extraction_logs (giscode, record_id, status) VALUES (?, ?, ?)",
                        (giscode, str(plotno), 'SUCCESS'))
            conn.commit()
            success_count += 1

            if idx % 25 == 0 or idx == len(remaining_plots):
                logger.info(f"Progress: [{idx}/{len(remaining_plots)}] processed. Total saved in DB: {success_count}/{total_plots}")

        except Exception as e:
            logger.error(f"Error saving plot {plotno}: {e}")
            conn.rollback()

    conn.close()

    # Generate Final GeoJSON, KML, and Excel from SQLite DB
    logger.info("Generating Consolidated Full-Village Deliverables from Database...")
    generate_consolidated_village_files(giscode, village_name, taluka_name)

def generate_consolidated_village_files(giscode, village_name, taluka_name):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    db_path = "SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite"
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.execute('''
        SELECT 
            f.field_id, f.gat_no, f.survey_no, f.plot_id, f.area_sqm,
            f.recorded_area_ha, f.pot_kharaba_ha, f.geometry_wkt_wgs84,
            f.centroid_lat, f.centroid_lon, f.bbox_wgs84, f.is_valid_geom
        FROM fields f
        JOIN villages v ON f.village_id = v.village_id
        WHERE v.giscode = ?
        ORDER BY CAST(f.gat_no AS INTEGER), f.gat_no
    ''', (giscode,))

    fields = cur.fetchall()
    logger.info(f"Fetched {len(fields)} fields from database for final consolidation.")

    geojson_features = []
    kml_placemarks = []
    excel_rows = []

    for idx, f in enumerate(fields, start=1):
        (fid, gat_no, sno, pid, area_sqm, rec_a, pk_a, geom_wkt, c_lat, c_lon, bbox_str, is_valid) = f

        cur.execute('''
            SELECT sub_survey_no, holder_name, khata_no, recorded_area, pot_kharaba
            FROM field_owners WHERE field_id = ? ORDER BY holder_order
        ''', (fid,))
        owners = []
        for ow in cur.fetchall():
            owners.append({
                "sub_survey_no": ow[0],
                "holder_name": ow[1],
                "khata_no": ow[2],
                "recorded_area": ow[3],
                "pot_kharaba": ow[4]
            })

        if not geom_wkt:
            continue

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

        feat = {
            "type": "Feature",
            "id": f"PUNE_BARAMATI_MALEGAON_BUDRUK_GAT_{gat_no}",
            "geometry": {"type": "Polygon", "coordinates": [pts]},
            "properties": {
                "district": "Pune",
                "taluka": taluka_name,
                "village": village_name,
                "giscode": giscode,
                "gat_number": gat_no,
                "plot_id": pid,
                "area_sqm": area_sqm,
                "centroid_latitude": c_lat,
                "centroid_longitude": c_lon,
                "geometry_is_valid": bool(is_valid),
                "total_holders": len(owners),
                "landholders": owners
            }
        }
        geojson_features.append(feat)

        holder_str = "<br/>".join([f"• {o['holder_name']} (Khata: {o['khata_no']})" for o in owners[:4]])
        if len(owners) > 4:
            holder_str += f"<br/>...and {len(owners)-4} more co-holders"

        placemark = f"""
        <Placemark>
          <name>Gat {gat_no}</name>
          <description><![CDATA[
            <b>Village:</b> {village_name} ({taluka_name})<br/>
            <b>Gat:</b> {gat_no}<br/>
            <b>Area:</b> {area_sqm} m²<br/>
            <b>Total Holders:</b> {len(owners)}<br/>
            {holder_str}
          ]]></description>
          <Polygon>
            <extrude>1</extrude>
            <altitudeMode>clampToGround</altitudeMode>
            <outerBoundaryIs><LinearRing><coordinates>{' '.join(kml_coords_list)}</coordinates></LinearRing></outerBoundaryIs>
          </Polygon>
        </Placemark>"""
        kml_placemarks.append(placemark)

        p_name = owners[0]['holder_name'] if owners else 'N/A'
        p_khata = owners[0]['khata_no'] if owners else 'N/A'
        p_area = owners[0]['recorded_area'] if owners else 'N/A'
        excel_rows.append([
            idx, "Pune", taluka_name, village_name, gat_no,
            area_sqm, p_area, p_khata, p_name, len(owners),
            c_lat, c_lon, "Valid" if is_valid else "Invalid"
        ])

    conn.close()

    # 1. Save Full GeoJSON
    geojson_out = {
        "type": "FeatureCollection",
        "name": f"Malegaon_Budruk_Complete_Gat_Boundaries",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": geojson_features
    }
    out_geojson_path = "SoilPilot_Pune_District_Data/04_Final_GeoJSON/Malegaon_Budruk_Complete_Gat_Boundaries.geojson"
    with open(out_geojson_path, 'w', encoding='utf-8') as f:
        json.dump(geojson_out, f, indent=2, ensure_ascii=False)
    logger.info(f"Saved Complete GeoJSON: {out_geojson_path} ({len(geojson_features)} features)")

    # Also update Pune_District_Gat_Boundaries.geojson
    with open("SoilPilot_Pune_District_Data/04_Final_GeoJSON/Pune_District_Gat_Boundaries.geojson", 'w', encoding='utf-8') as f:
        json.dump(geojson_out, f, indent=2, ensure_ascii=False)

    # 2. Save KML
    kml_doc = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>Malegaon Budruk Complete Cadastral Map</name>
    {''.join(kml_placemarks)}
  </Document>
</kml>"""
    out_kml_path = "SoilPilot_Pune_District_Data/06_KML_Files/Malegaon_Budruk_Complete_Gat_Boundaries.kml"
    with open(out_kml_path, 'w', encoding='utf-8') as f:
        f.write(kml_doc)
    logger.info(f"Saved Complete KML: {out_kml_path}")

    # 3. Save Excel
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Gat_Records"

    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
    thin_border = Border(
        left=Side(style='thin', color='D9D9D9'), right=Side(style='thin', color='D9D9D9'),
        top=Side(style='thin', color='D9D9D9'), bottom=Side(style='thin', color='D9D9D9')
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

    out_excel_path = "SoilPilot_Pune_District_Data/07_Excel_Reports/Malegaon_Budruk_Complete_Cadastral_Records.xlsx"
    wb.save(out_excel_path)
    wb.save("SoilPilot_Pune_District_Data/07_Excel_Reports/Pune_District_Gat_Boundaries.xlsx")
    logger.info(f"Saved Complete Excel: {out_excel_path} ({len(excel_rows)} rows)")

if __name__ == "__main__":
    run_full_village_extraction()
