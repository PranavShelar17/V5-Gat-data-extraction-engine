# SoilPilot – Digital Soil Mapping & Soil Health Portal
## Phase 1 Deliverable: BhuNaksha Website Workflow & Field Dictionary

### 1. Executive Overview
The Maharashtra BhuNaksha portal (`https://mahabhunakasha.mahabhumi.gov.in/27/index.html`) is the official cadastral mapping portal operated by the Department of Revenue and Forest, Government of Maharashtra, powered by the National Informatics Centre (NIC) BhuNaksha 4.0 software suite.

This document records the exact public portal workflow, DOM structure, client-side OpenLayers 3 architecture, and data dictionary for cadastral records.

---

### 2. Website Architecture & User Navigation Flow

#### Step 1: Portal Access and Initial Session Negotiation
- **URL**: `https://mahabhunakasha.mahabhumi.gov.in/27/index.html`
- **Initial Redirect**: The server issues an HTTP 302 Found redirect to negotiate a reverse proxy / WAF security cookie (`bnxpx9vG`).
- **Client Bootstrap**: The portal loads OpenLayers 3 (`ol.js`), Bootstrap 3, jQuery 3.1.0, JSTS (JavaScript Topology Suite), and custom scripts `config.js` and `georef.js`.
- **Visitor Counter**: The portal fires an asynchronous AJAX POST to `../rest/user/getVisitorStats/` with `state: "27"`.

#### Step 2: Administrative Hierarchy Selection
The portal renders a cascading dropdown menu inside the `#location_table` element in the sidebar:
1. **Level 0 (State)**: Automatically populated with Maharashtra (`code: "27"`, `value: "Maharastra"`).
2. **Level 1 (Category)**: Populated via `../rest/VillageMapService/ListsAfterLevelGeoref` (`level: 0`).
   - `R` – Rural (Village Map / VM)
   - `U` – Urban (Cadastral Map / CM)
3. **Level 2 (District)**: Populated via `ListsAfterLevelGeoref` (`level: 1, codes: "R,"`).
   - Pune District is Code `25` (`पुणे`).
4. **Level 3 (Taluka)**: Populated via `ListsAfterLevelGeoref` (`level: 2, codes: "R,25,"`).
   - Pune District contains 13 administrative Talukas:
     - 01: जुन्नर (Junnar)
     - 02: आंबेगाव (Ambegaon)
     - 03: शिरुर (Shirur)
     - 04: खेड (Khed)
     - 05: मावळ (Maval)
     - 06: मुळ्शी (Mulshi)
     - 07: हवेली (Haveli)
     - 09: दौंड (Daund)
     - 10: पुरंदर (Purandar)
     - 11: वेल्हा (Velhe)
     - 12: भोर (Bhor)
     - 13: बारामती (Baramati)
     - 14: ईंदापुर (Indapur)
5. **Level 4 (Village)**: Populated via `ListsAfterLevelGeoref` (`level: 3, codes: "R,25,{taluka_code},"`)
   - Returns 18-digit village census/revenue codes (e.g., `272500130317880000` for Malegaon Budruk).

#### Step 3: Village Map Display & Gat Listing
Upon selecting a village:
- `loadMap()` is triggered.
- `giscode` is synthesized using the deterministic client function `selectedLevels1()`:
  $$\text{GISCode} = \text{CategoryPrefix} + \text{DistrictCode} + \text{TalukaCode} + \text{VillageCode}$$
  For Rural Malegaon Budruk: `RVM` + `25` + `13` + `272500130317880000` = `RVM2513272500130317880000`.
- The map view requests village extent via `POST ../rest/MapInfo/getVVVVExtentGeoref`.
- The village raster boundary layer is rendered via `ol.source.ImageWMS` requesting `../WMS?LAYERS=VILLAGE_MAP`.
- The survey number dropdown (`#surveyNumber`) is populated via `POST ../rest/VillageMapService/kidelistFromGisCodeMH`.

#### Step 4: Gat Selection & Cadastral Inspection
- Selecting or typing a Gat Number (e.g. `1`) triggers `selectPlot1(plotNo)`.
- Client calls `POST ../rest/MapInfo/getPlotInfo`.
- Client calls `POST ../rest/MapInfo/getExtentGeoref` to fit the map view to the plot.
- A highlight overlay is loaded from `../WMS?LAYERS=PLOT_LIST&STYLES=PLOT_SELECTION`.
- Plot attributes and landholder records are displayed in the `#plotinfo` panel.

---

### 3. Data Field Dictionary

| Category | Field Name | Data Type | Source Path / Key | Description / Example |
| :--- | :--- | :--- | :--- | :--- |
| **Admin** | State Name | String | Hardcoded / API | `Maharashtra` |
| **Admin** | State Code | String | `state` | `27` |
| **Admin** | Category | String | `level_1` | `R` (Rural) / `U` (Urban) |
| **Admin** | District Name | String | `ListsAfterLevelGeoref` | `पुणे` (Pune) |
| **Admin** | District Code | String | `level_2` | `25` |
| **Admin** | Taluka Name | String | `ListsAfterLevelGeoref` | `बारामती` (Baramati) |
| **Admin** | Taluka Code | String | `level_3` | `13` |
| **Admin** | Village Name | String | `ListsAfterLevelGeoref` | `माळेगांव बुद्रुक` (Malegaon Budruk) |
| **Admin** | Village Code | String | `level_4` | `272500130317880000` |
| **Admin** | GIS Code | String | `giscode` | `RVM2513272500130317880000` |
| **Plot** | Gat / Plot No | String | `plotno` | `1` |
| **Plot** | Plot ID | String | `plotid` | `XQ--SqQzS4GJp78zpmvloQ` (NIC internal hash) |
| **Plot** | Total Area (Sq M) | Float | `area` | `1552.04` (Calculated polygon area in m²) |
| **Plot** | Formatted Area | String | `formatedArea` | `"1552.04"` |
| **Plot** | Map Area | Float | `map_area` | `1552.038915941832` |
| **Plot** | Recorded Area (Ha) | Float | Parsed from `info` | `0.0300` Hectares (from RoR 7/12) |
| **Plot** | Pot Kharaba (Ha) | Float | Parsed from `info` | `0.0000` Hectares (unfit for cultivation) |
| **GIS** | Native Geometry | WKT MultiPolygon | `the_geom` | MultiPolygon in EPSG:32643 (UTM Zone 43N) |
| **GIS** | Native Bounding Box | Floats (4) | `xmin, ymin, xmax, ymax` | UTM Zone 43N meters |
| **GIS** | Geographic Extent | Floats (4) | `getExtentGeoref` | EPSG:4326 degrees (WGS84) |
| **GIS** | Centroid | Coordinates | Derived | Calculated from transformed EPSG:4326 polygon |
| **Landholder** | Khata Number | String | Parsed from `info` | `7601`, `809`, `7278`, etc. |
| **Landholder** | Recorded Holder Name | String (Marathi) | Parsed from `info` | Single or multiple comma-separated names |
| **Landholder** | Sub-survey / Plot No | String | Parsed from `info` | `1`, `1/2/3/प्लॉट 1`, `1/2/3/प्लॉट 2`, etc. |
