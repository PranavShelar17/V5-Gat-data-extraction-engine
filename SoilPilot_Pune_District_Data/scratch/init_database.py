import sqlite3
import json
import os

db_path = 'SoilPilot_Pune_District_Data/03_Processed_GIS/soilpilot_cadastral.sqlite'
if os.path.exists(db_path):
    os.remove(db_path)

conn = sqlite3.connect(db_path)
cur = conn.cursor()

# Create Tables
cur.executescript('''
CREATE TABLE districts (
    district_id INTEGER PRIMARY KEY AUTOINCREMENT,
    district_name TEXT NOT NULL,
    district_code TEXT UNIQUE NOT NULL,
    state_code TEXT NOT NULL DEFAULT '27',
    state_name TEXT NOT NULL DEFAULT 'Maharashtra'
);

CREATE TABLE talukas (
    taluka_id INTEGER PRIMARY KEY AUTOINCREMENT,
    district_id INTEGER NOT NULL REFERENCES districts(district_id),
    taluka_name TEXT NOT NULL,
    taluka_code TEXT NOT NULL,
    category TEXT DEFAULT 'Rural',
    UNIQUE(district_id, taluka_code)
);

CREATE TABLE villages (
    village_id INTEGER PRIMARY KEY AUTOINCREMENT,
    taluka_id INTEGER NOT NULL REFERENCES talukas(taluka_id),
    village_name TEXT NOT NULL,
    village_code TEXT NOT NULL,
    giscode TEXT UNIQUE NOT NULL,
    has_map INTEGER DEFAULT 1,
    data_status TEXT DEFAULT 'Available'
);

CREATE TABLE fields (
    field_id INTEGER PRIMARY KEY AUTOINCREMENT,
    village_id INTEGER NOT NULL REFERENCES villages(village_id),
    gat_no TEXT NOT NULL,
    survey_no TEXT NOT NULL,
    plot_id TEXT,
    area_sqm REAL,
    recorded_area_ha REAL,
    pot_kharaba_ha REAL,
    source_crs TEXT DEFAULT 'EPSG:32643',
    geometry_wkt_wgs84 TEXT,
    centroid_lat REAL,
    centroid_lon REAL,
    bbox_wgs84 TEXT,
    is_valid_geom INTEGER DEFAULT 1,
    extraction_date TEXT,
    UNIQUE(village_id, gat_no)
);

CREATE TABLE field_owners (
    owner_record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    field_id INTEGER NOT NULL REFERENCES fields(field_id),
    sub_survey_no TEXT,
    holder_name TEXT NOT NULL,
    khata_no TEXT,
    recorded_area REAL,
    pot_kharaba REAL,
    holder_order INTEGER DEFAULT 1,
    extraction_date TEXT
);

CREATE TABLE extraction_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT DEFAULT 'BhuNaksha_MH_REST',
    giscode TEXT,
    record_id TEXT,
    extraction_date TEXT,
    status TEXT NOT NULL,
    http_status INTEGER,
    error_message TEXT,
    retry_count INTEGER DEFAULT 0
);

CREATE INDEX idx_fields_village ON fields(village_id);
CREATE INDEX idx_fields_gat ON fields(gat_no);
CREATE INDEX idx_owners_field ON field_owners(field_id);
CREATE INDEX idx_villages_gis ON villages(giscode);
''')

# Populate Pune District
cur.execute("INSERT INTO districts (district_name, district_code) VALUES (?, ?)", ('Pune (पुणे)', '25'))
district_id = cur.lastrowid

# Load Inventory JSON
with open('SoilPilot_Pune_District_Data/02_Raw_Extracted_Data/pune_district_village_inventory.json', 'r', encoding='utf-8') as f:
    villages_data = json.load(f)

# Insert Talukas
taluka_map = {}
for v in villages_data:
    t_code = v['taluka_code']
    t_name = v['taluka_name']
    if t_code not in taluka_map:
        cur.execute("INSERT INTO talukas (district_id, taluka_name, taluka_code, category) VALUES (?, ?, ?, ?)",
                    (district_id, t_name, t_code, v['category']))
        taluka_map[t_code] = cur.lastrowid

# Insert Villages
village_inserts = [
    (taluka_map[v['taluka_code']], v['village_name'], v['village_code'], v['gis_code'], 1 if v['has_map'] else 0, v['data_status'])
    for v in villages_data
]
cur.executemany("INSERT INTO villages (taluka_id, village_name, village_code, giscode, has_map, data_status) VALUES (?, ?, ?, ?, ?, ?)", village_inserts)

conn.commit()

# Verify counts
cur.execute("SELECT COUNT(*) FROM districts")
d_cnt = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM talukas")
t_cnt = cur.fetchone()[0]
cur.execute("SELECT COUNT(*) FROM villages")
v_cnt = cur.fetchone()[0]

print(f"Database initialized: {db_path}")
print(f"Districts: {d_cnt}, Talukas: {t_cnt}, Villages: {v_cnt}")

conn.close()
