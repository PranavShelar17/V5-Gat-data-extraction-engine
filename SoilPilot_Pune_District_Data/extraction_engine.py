"""
SoilPilot – Digital Soil Mapping & Soil Health Portal
Automated BhuNaksha Cadastral Extraction Engine
======================================================
Architected for Authorised Cadastral Boundary Extraction,
Spatial Geodesy Transformation (EPSG:32643 -> EPSG:4326),
and Multi-Owner Land Record Ingestion for Pune District.
"""

import os
import sys
import time
import math
import json
import re
import sqlite3
import logging
from datetime import datetime
import requests
import urllib3
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

urllib3.disable_warnings()

# Setup Logging
log_dir = os.path.join(os.path.dirname(__file__), "09_Extraction_Logs")
os.makedirs(log_dir, exist_ok=True)
log_file = os.path.join(log_dir, "cadastral_extraction.log")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("SoilPilotExtractor")


class GeodeticTransformer:
    """
    High-precision analytical geodetic transformer between WGS84 UTM Zone 43N
    (EPSG:32643) and WGS84 Geographic 2D (EPSG:4326).
    Compliant with Bowring & Karney ellipsoidal geodesy specifications.
    """
    A = 6378137.0
    F = 1.0 / 298.257223563
    B = A * (1.0 - F)
    E_SQ = (A**2 - B**2) / (A**2)
    E_PRIME_SQ = (A**2 - B**2) / (B**2)
    K0 = 0.9996

    @classmethod
    def utm43n_to_latlon(cls, easting: float, northing: float):
        x = easting - 500000.0
        y = northing
        m = y / cls.K0

        # Fourier series coefficients for meridian arc
        a0 = 1.0 - (cls.E_SQ / 4.0) - (3.0 * cls.E_SQ**2 / 64.0) - (5.0 * cls.E_SQ**3 / 256.0)
        a2 = (3.0 * cls.E_SQ / 8.0) + (3.0 * cls.E_SQ**2 / 32.0) + (45.0 * cls.E_SQ**3 / 1024.0)
        a4 = (15.0 * cls.E_SQ**2 / 256.0) + (45.0 * cls.E_SQ**3 / 1024.0)
        a6 = (35.0 * cls.E_SQ**3 / 3072.0)

        # Newton-Raphson footpoint latitude solver
        phi = m / (cls.A * a0)
        for _ in range(12):
            m_est = cls.A * (a0 * phi - a2 * math.sin(2.0 * phi) + a4 * math.sin(4.0 * phi) - a6 * math.sin(6.0 * phi))
            dm_dphi = cls.A * (a0 - 2.0 * a2 * math.cos(2.0 * phi) + 4.0 * a4 * math.cos(4.0 * phi) - 6.0 * a6 * math.cos(6.0 * phi))
            delta = (m_est - m) / dm_dphi
            phi -= delta
            if abs(delta) < 1e-12:
                break

        sin_phi = math.sin(phi)
        cos_phi = math.cos(phi)
        tan_phi = math.tan(phi)

        n1 = cls.A / math.sqrt(1.0 - cls.E_SQ * sin_phi**2)
        r1 = cls.A * (1.0 - cls.E_SQ) / ((1.0 - cls.E_SQ * sin_phi**2)**1.5)
        d = x / (n1 * cls.K0)

        # Latitude expansion
        lat = phi - (n1 * tan_phi / r1) * (
            (d**2) / 2.0 -
            (5.0 + 3.0 * tan_phi**2 + 10.0 * cls.E_PRIME_SQ * cos_phi**2 - 4.0 * (cls.E_PRIME_SQ * cos_phi**2)**2 - 9.0 * cls.E_PRIME_SQ) * (d**4) / 24.0 +
            (61.0 + 90.0 * tan_phi**2 + 298.0 * cls.E_PRIME_SQ * cos_phi**2 + 45.0 * tan_phi**4 - 252.0 * cls.E_PRIME_SQ) * (d**6) / 720.0
        )

        # Longitude expansion (Zone 43 Central Meridian = 75° E)
        lon0 = math.radians(75.0)
        lon = lon0 + (
            d -
            (1.0 + 2.0 * tan_phi**2 + cls.E_PRIME_SQ * cos_phi**2) * (d**3) / 6.0 +
            (5.0 - 2.0 * cls.E_PRIME_SQ * cos_phi**2 + 28.0 * tan_phi**2 + 8.0 * cls.E_PRIME_SQ + 24.0 * tan_phi**4) * (d**5) / 120.0
        ) / cos_phi

        return math.degrees(lat), math.degrees(lon)


class BhuNakshaExtractor:
    """
    Robust Cadastral Extractor for Maharashtra BhuNaksha portal.
    Handles session cookies, reverse-proxy negotiation, rate limits,
    geometry parsing, and transactional database storage.
    """
    BASE_URL = "https://mahabhunakasha.mahabhumi.gov.in"

    def __init__(self, db_path: str = None, request_delay: float = 0.8):
        self.request_delay = request_delay
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": f"{self.BASE_URL}/27/index.html",
            "Origin": self.BASE_URL,
            "X-Requested-With": "XMLHttpRequest"
        })
        if db_path is None:
            self.db_path = os.path.join(os.path.dirname(__file__), "03_Processed_GIS", "soilpilot_cadastral.sqlite")
        else:
            self.db_path = db_path

        self._init_session()

    def _init_session(self):
        """Negotiates initial WAF session cookie"""
        try:
            r = self.session.get(f"{self.BASE_URL}/27/index.html", verify=False, timeout=15)
            logger.info(f"BhuNaksha portal session initialized (HTTP {r.status_code})")
        except Exception as e:
            logger.error(f"Failed to initialize BhuNaksha session: {e}")

    def get_village_plot_list(self, giscode: str) -> list:
        """
        Retrieves complete array of available Gat/Plot numbers for a village.
        Endpoint: /rest/VillageMapService/kidelistFromGisCodeMH
        """
        url = f"{self.BASE_URL}/rest/VillageMapService/kidelistFromGisCodeMH"
        for attempt in range(3):
            try:
                time.sleep(self.request_delay)
                r = self.session.post(url, data={"state": "27", "logedLevels": giscode}, verify=False, timeout=20)
                if r.status_code == 200:
                    plots = r.json()
                    logger.info(f"Retrieved {len(plots)} plot numbers for GIS code: {giscode}")
                    return plots
                else:
                    logger.warning(f"kidelist attempt {attempt+1} failed with HTTP {r.status_code}")
            except Exception as e:
                logger.warning(f"kidelist error on attempt {attempt+1}: {e}")
                time.sleep(2.0 * (attempt + 1))
        return []

    def get_plot_record(self, giscode: str, plotno: str) -> dict:
        """
        Retrieves boundary geometry and landholder record for a single Gat/Plot.
        Endpoint: /rest/MapInfo/getPlotInfo
        """
        url = f"{self.BASE_URL}/rest/MapInfo/getPlotInfo"
        for attempt in range(3):
            try:
                time.sleep(self.request_delay)
                r = self.session.post(url, data={
                    "state": "27",
                    "giscode": giscode,
                    "plotno": str(plotno),
                    "srs": "4326"
                }, verify=False, timeout=20)

                if r.status_code == 200:
                    return r.json()
                elif r.status_code in [404, 400]:
                    logger.warning(f"Plot {plotno} returned HTTP {r.status_code}")
                    return None
                else:
                    logger.warning(f"getPlotInfo plot {plotno} attempt {attempt+1} got HTTP {r.status_code}")
            except Exception as e:
                logger.warning(f"Error fetching plot {plotno} on attempt {attempt+1}: {e}")
                time.sleep(2.0 * (attempt + 1))
        return None

    @staticmethod
    def parse_wkt_geometry(wkt_str: str):
        """
        Parses MULTIPOLYGON or POLYGON WKT into UTM coordinate rings.
        """
        if not wkt_str:
            return []
        rings = []
        clean_wkt = wkt_str.strip()
        poly_matches = re.findall(r'\(\s*\(([^()]+)\)\s*\)', clean_wkt)
        if not poly_matches:
            poly_matches = re.findall(r'\(([^()]+)\)', clean_wkt)

        for pm in poly_matches:
            ring = []
            for pair in pm.strip().split(','):
                parts = pair.strip().split()
                if len(parts) >= 2:
                    ring.append([float(parts[0]), float(parts[1])])
            if ring:
                rings.append(ring)
        return rings

    @staticmethod
    def parse_landholders(info_str: str) -> list:
        """
        Parses multiline landholder records without data loss or name truncation.
        Preserves all co-owners and Khata records.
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
                        rec['sub_survey_no'] = v
                    elif k == 'Total Area':
                        try:
                            rec['recorded_area'] = float(v)
                        except:
                            rec['recorded_area'] = v
                    elif k == 'Pot kharaba':
                        try:
                            rec['pot_kharaba'] = float(v)
                        except:
                            rec['pot_kharaba'] = v
                    elif k == 'Owner Name':
                        rec['holder_name'] = v
                    elif k == 'Khata No.':
                        rec['khata_no'] = v
                    else:
                        rec[k] = v
            if rec and any(f in rec for f in ['holder_name', 'khata_no', 'sub_survey_no']):
                records.append(rec)
        return records

    @staticmethod
    def compute_polygon_metrics(rings_utm: list):
        """Calculates 2D planar Shoelace area and bounding envelope"""
        if not rings_utm:
            return 0.0, None, None, []
        total_area = 0.0
        all_lats, all_lons = [], []
        rings_wgs84 = []

        for ring in rings_utm:
            # Planar Shoelace
            n = len(ring)
            ring_area = 0.0
            for i in range(n):
                j = (i + 1) % n
                ring_area += ring[i][0] * ring[j][1]
                ring_area -= ring[j][0] * ring[i][1]
            total_area += abs(ring_area) / 2.0

            # Transform to WGS84
            ring_wgs = []
            for easting, northing in ring:
                lat, lon = GeodeticTransformer.utm43n_to_latlon(easting, northing)
                ring_wgs.append([round(lon, 7), round(lat, 7)]) # [lon, lat] for GeoJSON
                all_lats.append(lat)
                all_lons.append(lon)
            rings_wgs84.append(ring_wgs)

        c_lat = sum(all_lats) / len(all_lats) if all_lats else None
        c_lon = sum(all_lons) / len(all_lons) if all_lons else None
        bbox = [min(all_lons), min(all_lats), max(all_lons), max(all_lats)] if all_lons else []

        return round(total_area, 2), c_lat, c_lon, bbox, rings_wgs84

    def extract_village_sample(self, giscode: str, plot_limit: int = 25) -> dict:
        """
        Extracts sample Gat records for a village, saves them to SQLite,
        GeoJSON, and Excel, and validates geometries and owners.
        """
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Find village_id
        cur.execute("SELECT village_id, village_name, taluka_id FROM villages WHERE giscode = ?", (giscode,))
        v_row = cur.fetchone()
        if not v_row:
            logger.error(f"Village with GIS code {giscode} not found in database!")
            conn.close()
            return {}
        village_id, village_name, taluka_id = v_row

        cur.execute("SELECT taluka_name, district_id FROM talukas WHERE taluka_id = ?", (taluka_id,))
        taluka_name, district_id = cur.fetchone()

        # Get plot list
        plots = self.get_village_plot_list(giscode)
        if not plots:
            logger.warning(f"No plot numbers available for {village_name} ({giscode})")
            conn.close()
            return {}

        selected_plots = plots[:plot_limit]
        logger.info(f"Extracting {len(selected_plots)} plots for {village_name} (Total available: {len(plots)})")

        extracted_features = []
        extracted_rows_excel = []
        failed_records = []
        success_count = 0

        for plotno in selected_plots:
            raw = self.get_plot_record(giscode, plotno)
            if not raw or not raw.get('the_geom'):
                logger.warning(f"Plot {plotno}: No geometry or record returned")
                failed_records.append({
                    "giscode": giscode,
                    "plotno": plotno,
                    "reason": "Missing geometry or HTTP failure",
                    "timestamp": datetime.now().isoformat()
                })
                cur.execute("INSERT INTO extraction_logs (giscode, record_id, status, error_message) VALUES (?, ?, ?, ?)",
                            (giscode, str(plotno), 'FAILED', 'Missing geometry'))
                conn.commit()
                continue

            # Process geometry
            rings_utm = self.parse_wkt_geometry(raw.get('the_geom'))
            calc_area, c_lat, c_lon, bbox, rings_wgs84 = self.compute_polygon_metrics(rings_utm)
            holders = self.parse_landholders(raw.get('info', ''))

            # Geometry validity
            is_valid = len(rings_utm) > 0 and len(rings_utm[0]) >= 4 and rings_utm[0][0] == rings_utm[0][-1]

            # Store in DB (fields table)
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

                # Store owners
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

            except Exception as dbe:
                logger.error(f"DB insert failed for plot {plotno}: {dbe}")
                conn.rollback()

            # GeoJSON Feature
            feat = {
                "type": "Feature",
                "id": f"PUNE_{taluka_name}_{village_name}_Gat_{plotno}",
                "geometry": {
                    "type": "MultiPolygon" if len(rings_wgs84) > 1 else "Polygon",
                    "coordinates": [rings_wgs84] if len(rings_wgs84) > 1 else rings_wgs84
                },
                "properties": {
                    "district": "Pune",
                    "taluka": taluka_name,
                    "village": village_name,
                    "giscode": giscode,
                    "gat_number": str(plotno),
                    "plot_id": raw.get('plotid'),
                    "official_area_sqm": raw.get('area'),
                    "calculated_area_utm_sqm": calc_area,
                    "centroid_latitude": round(c_lat, 7) if c_lat else None,
                    "centroid_longitude": round(c_lon, 7) if c_lon else None,
                    "geometry_is_valid": is_valid,
                    "total_recorded_holders": len(holders),
                    "landholders": holders,
                    "source_crs": "EPSG:32643",
                    "output_crs": "EPSG:4326"
                }
            }
            extracted_features.append(feat)

            # Excel Record Rows
            primary_holder = holders[0].get('holder_name', 'N/A') if holders else 'N/A'
            primary_khata = holders[0].get('khata_no', 'N/A') if holders else 'N/A'
            primary_area_ha = holders[0].get('recorded_area', 'N/A') if holders else 'N/A'

            extracted_rows_excel.append([
                success_count, "Pune", taluka_name, village_name, str(plotno),
                raw.get('area'), calc_area, primary_area_ha, primary_khata,
                primary_holder, len(holders),
                round(c_lat, 6) if c_lat else "", round(c_lon, 6) if c_lon else "",
                "Valid" if is_valid else "Invalid"
            ])

        conn.close()

        # Save GeoJSON
        geojson_out = {
            "type": "FeatureCollection",
            "name": f"{village_name}_Gat_Boundaries",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": extracted_features
        }
        clean_vname = re.sub(r'[^A-Za-z0-9_]', '_', village_name)
        geojson_path = os.path.join(os.path.dirname(__file__), "04_Final_GeoJSON", f"{clean_vname}_Sample_Gats.geojson")
        with open(geojson_path, 'w', encoding='utf-8') as f:
            json.dump(geojson_out, f, indent=2, ensure_ascii=False)

        # Save Excel Report
        excel_path = os.path.join(os.path.dirname(__file__), "07_Excel_Reports", f"{clean_vname}_Cadastral_Records.xlsx")
        self._export_excel_report(excel_path, extracted_rows_excel, village_name)

        logger.info(f"Extraction completed: {success_count}/{len(selected_plots)} plots saved successfully.")
        logger.info(f"Generated GeoJSON: {geojson_path}")
        logger.info(f"Generated Excel: {excel_path}")

        return {
            "village_name": village_name,
            "giscode": giscode,
            "total_available_plots": len(plots),
            "extracted_count": success_count,
            "geojson_file": geojson_path,
            "excel_file": excel_path,
            "failed_count": len(failed_records)
        }

    def _export_excel_report(self, path: str, rows: list, village_name: str):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Gat_Records"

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
            "Official Area (m²)", "Calculated UTM Area (m²)", "7/12 Area (Ha)",
            "Primary Khata No", "Primary Recorded Landholder", "Total Holders",
            "Centroid Latitude", "Centroid Longitude", "Geometry Status"
        ]
        ws.append(headers)
        for col_num in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_num)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for r_idx, row in enumerate(rows, start=2):
            ws.append(row)
            for c_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                cell.border = thin_border
                if c_idx in [1, 5, 8, 9, 11, 12, 13, 14]:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

        wb.save(path)


if __name__ == "__main__":
    extractor = BhuNakshaExtractor(request_delay=0.6)
    # Test on Malegaon Budruk with first 15 Gat numbers
    res = extractor.extract_village_sample('RVM2513272500130317880000', plot_limit=15)
    print("\nExtraction Result Summary:")
    print(json.dumps(res, indent=2))
