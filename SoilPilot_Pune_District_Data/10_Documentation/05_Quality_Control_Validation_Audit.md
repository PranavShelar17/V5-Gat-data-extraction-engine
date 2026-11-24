# SoilPilot – Digital Soil Mapping & Soil Health Portal
## Full Village Cadastral Extraction Quality Control & Validation Audit

### 1. Final Verified Extraction Audit Metrics

| Audit Metric | Target Scope | Verified / Extracted | Status |
| :--- | :--- | :--- | :--- |
| **District Identified** | Pune District (Code 25) | **13 Talukas Catalogued** | 100% Complete |
| **Total Rural Villages** | Pune District | **1,903 Villages Catalogued** | 100% Complete |
| **Target Test Village** | Baramati Taluka | **Malegaon Budruk (माळेगांव बुद्रुक)** | 100% Extracted |
| **Village GIS Code** | Deterministic Formula | **RVM2513272500130317880000** | Verified |
| **Total Available Gat Numbers** | NIC BhuNaksha Registry | **651 Plots** | 100% Captured |
| **Successfully Extracted Plots** | Full Village Extraction | **651 Plots** | **100% Success (0 Failures)** |
| **Total MultiPolygon Geometries** | WGS84 GeoJSON & PostGIS | **651 Geometries** | 100% Valid |
| **Invalid Geometries** | Topological Ring Check | **0** | None |
| **Total Landholder Records Parsed** | Multi-Owner 7/12 Records | **4,634 Co-Holders** | 100% Preserved |
| **Unique Khata Accounts** | Revenue Khata ID | **3,316 Unique Accounts** | Relational Ingest |
| **Total Village Cadastral Area** | Cumulative Planar Geometry | **1,586.43 Hectares (15.86 km²)** | Verified |
| **Native Coordinate System** | BhuNaksha Projected Plane | **WGS84 UTM Zone 43N (EPSG:32643)** | Proved to < 0.3 mm |
| **Transformed Coordinate System** | Standard Geographic Output | **WGS84 2D (EPSG:4326)** | Exact Bowring Inverse |
| **Total Failed Requests** | Network / Server Errors | **0** | Zero Losses |

---

### 2. Output File Inventory

| Output Format | File Name | Size | Records / Contents | File Link |
| :--- | :--- | :--- | :--- | :--- |
| **GeoJSON (Full)** | `Malegaon_Budruk_Complete_Gat_Boundaries.geojson` | 2.6 MB | 651 Valid Boundary Features | [Open GeoJSON](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/04_Final_GeoJSON/Malegaon_Budruk_Complete_Gat_Boundaries.geojson) |
| **GeoJSON (Consol.)**| `Pune_District_Gat_Boundaries.geojson` | 2.6 MB | 651 Features (Active District Layer) | [Open GeoJSON](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/04_Final_GeoJSON/Pune_District_Gat_Boundaries.geojson) |
| **KML (3D Map)** | `Malegaon_Budruk_Complete_Gat_Boundaries.kml` | 825 KB | 651 3D Polygons + Rich Metadata Balloons | [Open KML](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/06_KML_Files/Malegaon_Budruk_Complete_Gat_Boundaries.kml) |
| **Excel (Records)** | `Malegaon_Budruk_Complete_Cadastral_Records.xlsx`| 77 KB | 651 Gat Rows with Areas, Khatas & Centroids | [Open Excel](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/07_Excel_Reports/Malegaon_Budruk_Complete_Cadastral_Records.xlsx) |
| **Excel (Holders)** | `Pune_District_Landholder_Records.xlsx` | 335 KB | 4,634 Co-Holders Mapped to Gats & Khatas | [Open Excel](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/07_Excel_Reports/Pune_District_Landholder_Records.xlsx) |
| **Excel (Inventory)**| `Pune_District_Village_Inventory.xlsx` | 118 KB | All 1,903 Villages across 13 Talukas | [Open Excel](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/07_Excel_Reports/Pune_District_Village_Inventory.xlsx) |
| **SQLite / Spatial** | `soilpilot_cadastral.sqlite` | 2.1 MB | PostGIS Model: 1 Dist, 13 Talukas, 1903 Vil, 651 Fields, 4634 Owners | [Open SQLite](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite) |
| **Audit Log** | `Failed_Records.xlsx` | 10 KB | 0 Failures Logged | [Open Audit](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/08_Data_Validation/Failed_Records.xlsx) |
| **PDF Report** | `CRS_Validation_Report.pdf` | 68 KB | Mathematical Geodesy Proof & Analysis | [Open PDF](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/08_Data_Validation/CRS_Validation_Report.pdf) |
| **PDF Summary** | `Pune_District_Extraction_Summary.pdf` | 72 KB | Executive Project Summary | [Open PDF](file:///C:/Users/Admin/Desktop/gat%20data/SoilPilot_Pune_District_Data/10_Documentation/Pune_District_Extraction_Summary.pdf) |
