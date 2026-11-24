-- =====================================================================
-- SoilPilot – Digital Soil Mapping & Soil Health Portal
-- Cadastral Data Model & PostGIS Schema Definition
-- Coverage: Pune District (13 Talukas, 1,903 Villages)
-- =====================================================================

-- 1. Enable PostGIS Extension
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;

-- 2. Administrative Tables
CREATE TABLE IF NOT EXISTS districts (
    district_id SERIAL PRIMARY KEY,
    district_name VARCHAR(100) NOT NULL,
    district_code VARCHAR(10) UNIQUE NOT NULL,
    state_code VARCHAR(10) NOT NULL DEFAULT '27',
    state_name VARCHAR(100) NOT NULL DEFAULT 'Maharashtra'
);

CREATE TABLE IF NOT EXISTS talukas (
    taluka_id SERIAL PRIMARY KEY,
    district_id INTEGER NOT NULL REFERENCES districts(district_id) ON DELETE CASCADE,
    taluka_name VARCHAR(100) NOT NULL,
    taluka_code VARCHAR(10) NOT NULL,
    category VARCHAR(20) DEFAULT 'Rural',
    CONSTRAINT unq_taluka_dist_code UNIQUE (district_id, taluka_code)
);

CREATE TABLE IF NOT EXISTS villages (
    village_id SERIAL PRIMARY KEY,
    taluka_id INTEGER NOT NULL REFERENCES talukas(taluka_id) ON DELETE CASCADE,
    village_name VARCHAR(150) NOT NULL,
    village_code VARCHAR(30) NOT NULL,
    giscode VARCHAR(50) UNIQUE NOT NULL,
    has_map BOOLEAN DEFAULT TRUE,
    data_status VARCHAR(50) DEFAULT 'Available'
);

-- 3. Cadastral Field / Gat Boundaries Table
CREATE TABLE IF NOT EXISTS fields (
    field_id SERIAL PRIMARY KEY,
    village_id INTEGER NOT NULL REFERENCES villages(village_id) ON DELETE CASCADE,
    gat_no VARCHAR(50) NOT NULL,
    survey_no VARCHAR(50) NOT NULL,
    plot_id VARCHAR(100),
    area_sqm NUMERIC(15, 4),
    recorded_area_ha NUMERIC(12, 6),
    pot_kharaba_ha NUMERIC(12, 6),
    source_crs VARCHAR(50) DEFAULT 'EPSG:32643',
    geometry_wgs84 GEOMETRY(MultiPolygon, 4326),
    centroid_lat NUMERIC(11, 8),
    centroid_lon NUMERIC(11, 8),
    bbox_wgs84 NUMERIC[],
    is_valid_geom BOOLEAN DEFAULT TRUE,
    extraction_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unq_field_village_gat UNIQUE (village_id, gat_no)
);

-- 4. Landholder / Record-of-Rights (7/12) Ownership Table (1-to-Many with fields)
CREATE TABLE IF NOT EXISTS field_owners (
    owner_record_id SERIAL PRIMARY KEY,
    field_id INTEGER NOT NULL REFERENCES fields(field_id) ON DELETE CASCADE,
    sub_survey_no VARCHAR(100),
    holder_name TEXT NOT NULL,
    khata_no VARCHAR(50),
    recorded_area NUMERIC(12, 6),
    pot_kharaba NUMERIC(12, 6),
    holder_order INTEGER DEFAULT 1,
    extraction_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 5. Audit & Extraction Logging Table
CREATE TABLE IF NOT EXISTS extraction_logs (
    log_id SERIAL PRIMARY KEY,
    source VARCHAR(100) DEFAULT 'BhuNaksha_MH_REST',
    giscode VARCHAR(50),
    record_id VARCHAR(50),
    extraction_date TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) NOT NULL, -- 'SUCCESS', 'FAILED', 'PARTIAL', 'NO_DATA'
    http_status INTEGER,
    error_message TEXT,
    retry_count INTEGER DEFAULT 0
);

-- 6. Spatial and Attribute Indexes
CREATE INDEX IF NOT EXISTS idx_fields_geom ON fields USING GIST (geometry_wgs84);
CREATE INDEX IF NOT EXISTS idx_fields_gat_no ON fields (gat_no);
CREATE INDEX IF NOT EXISTS idx_fields_village ON fields (village_id);
CREATE INDEX IF NOT EXISTS idx_field_owners_field ON field_owners (field_id);
CREATE INDEX IF NOT EXISTS idx_field_owners_khata ON field_owners (khata_no);
CREATE INDEX IF NOT EXISTS idx_villages_giscode ON villages (giscode);
CREATE INDEX IF NOT EXISTS idx_extraction_logs_status ON extraction_logs (status);

-- 7. Analytical Views for SoilPilot
CREATE OR REPLACE VIEW v_soilpilot_farm_boundaries AS
SELECT 
    f.field_id,
    d.district_name,
    t.taluka_name,
    v.village_name,
    v.village_code,
    f.gat_no,
    f.area_sqm,
    f.recorded_area_ha,
    f.centroid_lat,
    f.centroid_lon,
    COUNT(fo.owner_record_id) AS total_holders,
    f.geometry_wgs84
FROM fields f
JOIN villages v ON f.village_id = v.village_id
JOIN talukas t ON v.taluka_id = t.taluka_id
JOIN districts d ON t.district_id = d.district_id
LEFT JOIN field_owners fo ON f.field_id = fo.field_id
GROUP BY f.field_id, d.district_name, t.taluka_name, v.village_name, v.village_code, f.gat_no, f.area_sqm, f.recorded_area_ha, f.centroid_lat, f.centroid_lon, f.geometry_wgs84;
