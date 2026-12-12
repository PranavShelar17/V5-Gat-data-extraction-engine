# 01 — Stage B Source Data Verification (`Malegaon_Khurd`)

**Verification Date:** 2026-12-12  
**Source Database (Read-Only URI `?mode=ro`):** `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` (`126,197,760 bytes` / `120.35 MB`)  
**Target Village Code:** `272500130317870000`  
**GISCode:** `RVM2513272500130317870000`  
**Village Name:** `Malegaon_Khurd` (`माळेगांव खुर्द`)

---

## 1. Pre-Import vs. Expected Source Verification

| Check | Expected Scope | Verified SQLite Count (`?mode=ro`) | Match |
|---|---|---|---|
| Village row (`sqlite_id = 936`) | `1` village | `1` (`272500130317870000`) | **Exact Match** |
| Cadastral field rows (`fields`) | `222` parcels | `222` (`222` distinct `gat_no`) | **Exact Match** |
| 7/12 ownership rows (`field_owners`) | `1,640` owner records | `1,640` (`0` orphans) | **Exact Match** |
| Invalid Shapely WKT geometries | `0` expected | `0` | **Verified Clean** |
| Empty WKT geometries | `0` expected | `0` | **Verified Clean** |
| `NULL` `recorded_area_ha` | `—` | `0` | **Verified Clean** |
| Raw `fields.area_sqm` sum | — | `1,050.9877 Ha` | **Verified** |

*(Correction Note: An earlier SQL summary in Phase 3 planning joined `field_owners` before summing `area_sqm`; querying `fields` directly established the true raw area of `Malegaon_Khurd` as `1,050.9877 Ha`.)*

---

## 2. Read-Only File Checksum Integrity

- **Pre-Import SHA-256:** `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437`
- **Post-Import SHA-256:** `1bd15dccf1aeb92bc88b13ce311686b4f2f874d86708d2c344a6d8ac75ddb437`
- **Original SQLite Modified:** `False` (100% preserved)
