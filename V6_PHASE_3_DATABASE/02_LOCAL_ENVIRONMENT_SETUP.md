# 02 — Local Environment Setup Guide (Beginner-Friendly)

**Status:** **Tested and passed**  
**Selected Environment:** Option A — Local Docker Desktop (`postgis/postgis:16-3.4`) bound strictly to `127.0.0.1:5436`

---

## 1. Why Port `5436` Was Chosen

During inspection, three existing containers were already running on this machine:
- `soilpilot_db` on port `5432`
- `agridrone_postgres` on port `5433`
- `agridrone_p4_db` on port `5434`

Mapping `acis_v6_postgis` to **`127.0.0.1:5436:5432`** guarantees complete isolation: `acis_v6` never interferes with `soilpilot_db`, `dsm_soil_health`, or the read-only V5 SQLite file.

---

## 2. Step-by-Step PowerShell Commands to Manage Your Environment

### A. Start PostgreSQL + PostGIS (Docker)
Run in Windows PowerShell:
```powershell
cd "c:\Users\Admin\Desktop\gat data exction as per taluk\acis_v6\database"
docker compose up -d
docker compose ps
```
**Expected output:** `acis_v6_postgis` shows status `Up ... (healthy)`.

### B. Verify PostGIS Inside `psql`
```powershell
docker exec acis_v6_postgis psql -U acis_admin -d acis_v6 -c "SELECT PostGIS_Full_Version();"
```

### C. Activate the Isolated V6 Python Environment
```powershell
cd "c:\Users\Admin\Desktop\gat data exction as per taluk\acis_v6\backend"
.\.venv\Scripts\Activate.ps1
```
**Note:** Always keep `SoilPilot_Pune_District_Data\05_AI_Ground_Alignment\.venv` separate for legacy V5/V6 scripts.

### D. Common Errors & Quick Fixes
1. **`failed to connect to the docker API`** → Start **Docker Desktop** from Windows Start Menu and wait ~15 seconds until the whale icon stops animating.
2. **`port is already allocated`** → Change `POSTGRES_PORT` inside `acis_v6\.env` to another free localhost port (e.g. `5437`), then run `docker compose up -d`.
3. **Database GUI Connection (QGIS / DBeaver / pgAdmin):** Host `127.0.0.1`, Port `5436`, Database `acis_v6`, User `acis_admin`, Password from `acis_v6\.env`.
