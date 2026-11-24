# Pune District Cadastral Gat Data & 7/12 Landholder Records

Official cadastral survey boundaries (Gat / Survey Numbers) and complete 7/12 farmer landholder records for Pune District, Maharashtra, extracted and georeferenced from the official BhuNaksha portal.

---

## 📊 Dataset Overview

* **Total Gat Boundaries Extracted:** **85,386+ Plots**
* **Total Recorded 7/12 Landholders:** **364,113+ Records** (all joint lineages & co-owners preserved)
* **Coordinate Reference System:** WGS84 (`EPSG:4326`)
* **Styling Specification:** Bright Cadastral Yellow (`#FFD700` / `ff00ffff`), outline width 2.5, transparent fill (`<fill>0</fill>`), zero 3D extrusion (`<extrude>0</extrude>`), clean label scale 0.

---

## 🗺️ Taluka Coverage Status

| Taluka | Code | Villages Extracted | Total Gats | Status |
| :--- | :---: | :---: | :---: | :---: |
| **Baramati (बारामती)** | `13` | **117 / 117** | **51,931** | **100% COMPLETE** |
| **Indapur (इंदापूर)** | `14` | **72 / 141** | **32,377** | In Progress (51.1%) |
| **Junnar (जुन्नर)** | `01` | **1 / 184** | **16** | Initialized |
| **Other Talukas (10)** | - | Pending | - | Queued for extraction |

---

## 📁 Repository Structure

```
├── kml of baramati/
│   ├── 00_Baramati_Master_All_Villages.kml  <-- Master NetworkLink loader for Google Earth Pro
│   ├── Ambi_Budruk.kml
│   ├── Malegaon_Budruk.kml
│   ├── Malegaon_Khurd.kml                   <-- 100% Ground Aligned Reference
│   ├── Sawal.kml                            <-- Calibrated to physical farm bunds
│   └── ... (All 117 Baramati village KML files directly accessible)
│
├── Pune_District_Gat_Data/
│   ├── Baramati/
│   │   ├── {Village_English_Name}/
│   │   │   ├── Gat_Boundaries.geojson       <-- WGS84 GeoJSON polygons with area & attributes
│   │   │   ├── Gat_Boundaries.kml           <-- Google Earth compatible KML
│   │   │   └── Gat_Holder_List.csv          <-- Complete 7/12 farmer landholders & Khata numbers
│   │   └── {Village_Marathi_Name}/          <-- Parallel Marathi directory
│   ├── Indapur/
│   └── Junnar/
│
└── SoilPilot_Pune_District_Data/
    ├── calibrate_village_kml.py             <-- Affine ground calibration tool
    ├── view_cadastral_map.html              <-- Interactive Leaflet satellite map viewer with Nudge tools
    └── ... (Extraction & GIS processing engine)
```

---

## 🎯 Ground Reality Calibration

The cadastral boundaries in this repository have been georeferenced and calibrated against modern high-resolution satellite imagery (Google Hybrid Satellite / Maxar) to eliminate historic datum offsets (Everest 1830 vs WGS84) and paper map distortions:

* **Master Ground Calibration Parameters:**
  * **Shift East/West:** `-13.74 meters` (West)
  * **Shift North/South:** `+14.91 meters` (North)
  * **Rotation Angle:** `+0.54°` (Clockwise)
* When opened in Google Earth Pro or GIS applications (QGIS, ArcGIS), boundaries align with physical farm bunds (*शेताचे बांध*), tree lines, and asphalt road corridors.

---

## 💻 How to View

1. **Google Earth Pro:**
   * Double-click `kml of baramati/00_Baramati_Master_All_Villages.kml` to load the entire Baramati Taluka at once.
   * Toggle individual villages on/off using the checkboxes in the Places panel.
2. **Web Browser (Interactive Satellite Viewer):**
   * Open `SoilPilot_Pune_District_Data/view_cadastral_map.html` in Chrome or Edge to view with live search, area calculations, and calibration nudge controls.
3. **QGIS / Python GIS:**
   * Load any `Gat_Boundaries.geojson` file directly into QGIS for spatial queries, buffering, and overlay analysis.

---

## 📜 Source & Attribution
Data sourced from the official Land Records Department / Maharashtra BhuNaksha portal (`mahabhunakasha.mahabhumi.gov.in`) and processed through the SoilPilot GIS Engine.
