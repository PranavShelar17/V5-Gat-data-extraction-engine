# SoilPilot – Digital Soil Mapping & Soil Health Portal
## Phase 2 Deliverable: API Specification & Root Cause Analysis of Google Colab HTTP 405

### 1. Root Cause Analysis (RCA): Why Google Colab Returned HTTP 405 Method Not Allowed

#### Background Problem Statement
The user observed that executing `POST https://mahabhunakasha.mahabhumi.gov.in/rest/MapInfo/getPlotInfo` from Chrome Developer Tools yielded HTTP 200 with valid plot data, whereas invoking the exact same endpoint from a Python script in Google Colab returned **HTTP 405 Method Not Allowed** with an HTML error page.

#### Systematic Experimental Diagnosis
We systematically tested the endpoint under four distinct payload and protocol configurations:

1. **Configuration A: HTTP GET with query parameters**
   - Result: **HTTP 405 Method Not Allowed**
   - Response Body: Apache Tomcat default error template (`<title>Error</title> ... The requested method GET is not allowed for the specified resource.`)
   
2. **Configuration B: HTTP POST with `application/json` payload (`json=params`)**
   - Result: **HTTP 415 Unsupported Media Type**
   - Response Body: Same HTML error page. The Java REST framework (JAX-RS / Jersey / Spring MVC) backing BhuNaksha does not consume `@Consumes(MediaType.APPLICATION_JSON)` on this servlet; it exclusively consumes form data.

3. **Configuration C: HTTP POST without session initialization / cookies**
   - Result: **HTTP 302 Found** redirecting back to `/27/index.html` because the reverse proxy requires initial cookie negotiation (`bnxpx9vG`).

4. **Configuration D: HTTP POST with `requests.Session()` + `application/x-www-form-urlencoded` (`data=params`) + standard browser headers (`Referer`, `User-Agent`, `Origin`)**
   - Result: **HTTP 200 OK**
   - Response Body: Complete JSON object containing `area`, `the_geom`, `plotid`, `info`, and coordinate bounds.

#### Diagnostic Conclusion
In Google Colab, external requests failed for two primary reasons:
1. **Wrong Content-Type / Method**: In Python, developers commonly write `requests.post(url, json=payload)` instead of `requests.post(url, data=payload)`. In jQuery, `$.ajax({ type: "POST", data: { ... } })` defaults to `application/x-www-form-urlencoded`, whereas in Python `json=...` transmits `application/json`.
2. **Missing Session Context**: The BhuNaksha reverse proxy issues a security cookie on first visit to `/27/index.html`. Standalone stateless requests that hit `/rest/MapInfo/getPlotInfo` without an active session cookie are either rejected or redirected.

---

### 2. Comprehensive API Specification

All endpoints are hosted on base URL:
`https://mahabhunakasha.mahabhumi.gov.in`

#### Endpoint 1: Active State List
- **Route**: `POST /rest/Administration/ActiveStateList`
- **Headers**:
  - `Content-Type`: `application/x-www-form-urlencoded`
  - `User-Agent`: Modern browser User-Agent
  - `Referer`: `https://mahabhunakasha.mahabhumi.gov.in/27/index.html`
- **Request Body**: Empty (`{}`)
- **Response Format**: JSON Array
- **Sample Response**:
  ```json
  [
    {
      "code": "27",
      "value": "Maharastra",
      "extraParms": { "entry": [{ "key": {"type": "string", "value": "active"}, "value": {"type": "string", "value": "Y"} }] },
      "toStringIsCode": false,
      "toStringIsValue": false
    }
  ]
  ```

#### Endpoint 2: Administrative Hierarchy Listing (`ListsAfterLevelGeoref`)
- **Route**: `POST /rest/VillageMapService/ListsAfterLevelGeoref`
- **Content-Type**: `application/x-www-form-urlencoded`
- **Parameters**:
  - `state` (string): State code, e.g. `"27"`
  - `level` (string / int): Current administrative level (`0`, `1`, `2`, `3`)
  - `codes` (string): Comma-separated selected parent codes (e.g., `""`, `"R,"`, `"R,25,"`, `"R,25,13,"`)
  - `hasmap` (string): `"true"` to filter only units with cadastral map availability
- **Levels Mapping**:
  - Level 0 $\rightarrow$ Returns Categories (`R` - Rural, `U` - Urban)
  - Level 1 with `codes="R,"` $\rightarrow$ Returns All 36 Districts of Maharashtra
  - Level 2 with `codes="R,25,"` $\rightarrow$ Returns All 13 Talukas of Pune District
  - Level 3 with `codes="R,25,{taluka_code},"` $\rightarrow$ Returns All Villages under that Taluka

#### Endpoint 3: Village Plot List (`kidelistFromGisCodeMH`)
- **Route**: `POST /rest/VillageMapService/kidelistFromGisCodeMH`
- **Content-Type**: `application/x-www-form-urlencoded`
- **Parameters**:
  - `state` (string): `"27"`
  - `logedLevels` (string): The full GIS code of the village (e.g., `"RVM2513272500130317880000"`)
- **Response Format**: JSON Array of strings containing all plot / Gat numbers:
  ```json
  ["1", "10", "100", "101", "102", "103", ..., "99"]
  ```

#### Endpoint 4: Plot Boundary Geometry & Landholder Records (`getPlotInfo`)
- **Route**: `POST /rest/MapInfo/getPlotInfo`
- **Content-Type**: `application/x-www-form-urlencoded`
- **Parameters**:
  - `state` (string): `"27"`
  - `giscode` (string): Village GIS code
  - `plotno` (string): Gat / Survey / Plot Number (e.g., `"1"`)
  - `srs` (string): `"4326"`
- **Response Schema**:
  ```json
  {
    "area": 1552.04,
    "ymin": 2005027.0128000006,
    "xmin": 448514.5943999998,
    "ymax": 2005069.5757999998,
    "xmax": 448569.86849999987,
    "formatedArea": "1552.04",
    "plotno": "1",
    "scaleFactor": 1,
    "gisinfo": "Category : R Rural, District : 25 पुणे, Taluka : 13 बारामती, Village : 272500130317880000 माळेगांव बुद्रुक, ",
    "giscode": "RVM2513272500130317880000",
    "map_area": 1552.038915941832,
    "plotid": "XQ--SqQzS4GJp78zpmvloQ",
    "the_geom": "MULTIPOLYGON(((448551.7296000002 2005027.0128000006, ...)))",
    "info": "Survey No. : 1\nTotal Area : 0.0300\nPot kharaba : 0.0000\nOwner Name : ...\nKhata No. : 7601\n---------------------------------..."
  }
  ```

#### Endpoint 5: Geographic Extent Services
- **Route**: `POST /rest/MapInfo/getVVVVExtentGeoref` (Village Extent)
  - Parameters: `state="27"`, `giscode=giscode`, `srs="4326"`
  - Returns: Bounding box in geographic degrees WGS84 (`xmin, ymin, xmax, ymax`).
- **Route**: `POST /rest/MapInfo/getExtentGeoref` (Plot Extent)
  - Parameters: `state="27"`, `giscode=giscode`, `plotid=plotid`, `srs="4326"`
  - Returns: Plot bounding box in geographic degrees WGS84.

---

### 3. Compliance and Security Protocol
- No session credentials, cookies, or JSESSIONIDs are hardcoded, logged, or saved to disk.
- All requests adhere to polite rate limiting (1.0 to 1.5 seconds between requests) with exponential backoff on transient errors.
- External scraping of bulk personal land records without authorization is strictly prohibited; only the authorized cadastral boundaries and officially provided attributes within public project scope are extracted.
