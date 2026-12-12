# ACIS V6 Local Database Guide (PostgreSQL 16 + PostGIS 3.4)

This folder manages your local-only `acis_v6` spatial database via Docker Desktop.
It never modifies `SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite` or any `dsm_soil_health` database.

---

## 1. Quick Daily Commands (Windows PowerShell)

First move into this folder:

```powershell
cd "c:\Users\Admin\Desktop\gat data exction as per taluk\acis_v6\database"
```

- **Start the database:**
  ```powershell
  docker compose up -d
  ```
- **Check container status & health (`healthy`):**
  ```powershell
  docker compose ps
  ```
- **Stop the database (keeps your data safe inside Docker volume `acis_v6_pgdata`):**
  ```powershell
  docker compose stop
  ```
- **Restart the database:**
  ```powershell
  docker compose restart
  ```
- **View database logs:**
  ```powershell
  docker compose logs --tail=50 postgis
  ```

---

## 2. Inspecting the Database in Terminal

Open an interactive `psql` prompt inside the container:

```powershell
docker exec -it acis_v6_postgis psql -U acis_admin -d acis_v6
```

Inside `psql`, useful commands are:
- `\dt` — list all tables
- `\d+ parcel_geometry_versions` — inspect table columns & indexes
- `SELECT PostGIS_Full_Version();` — verify PostGIS
- `\q` — quit `psql`

---

## 3. Connecting from a Database GUI or QGIS

Use these connection settings in **pgAdmin**, **DBeaver**, or **QGIS Browser → PostgreSQL**:

- **Host:** `127.0.0.1`
- **Port:** `5436` *(mapped to container port `5432` to avoid existing containers on `5432`–`5434`)*
- **Database:** `acis_v6`
- **Username:** value of `POSTGRES_USER` in `acis_v6\.env` (`acis_admin`)
- **Password:** value of `POSTGRES_PASSWORD` in `acis_v6\.env`
- **SSL Mode:** `prefer` / `disable` (localhost container only)

---

## 4. Backup and Isolated Restore

- **Create a compressed custom backup (`.dump`) inside `acis_v6/database/backups/`:**
  ```powershell
  docker exec acis_v6_postgis pg_dump -U acis_admin -d acis_v6 -Fc -f /backups/acis_v6_backup.dump
  ```
- **Test restore safely into a separate temporary database (never overwrite `acis_v6`):**
  ```powershell
  docker exec acis_v6_postgis createdb -U acis_admin acis_v6_restore_test
  docker exec acis_v6_postgis pg_restore -U acis_admin -d acis_v6_restore_test --no-owner /backups/acis_v6_backup.dump
  ```
- **Drop the temporary test database once verified:**
  ```powershell
  docker exec acis_v6_postgis dropdb -U acis_admin acis_v6_restore_test
  ```
