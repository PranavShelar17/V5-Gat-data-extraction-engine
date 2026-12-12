-- Executed automatically by PostgreSQL image on first fresh volume initialization.
-- Ensures PostGIS spatial, topology, and UUID extensions are enabled in acis_v6.

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS postgis_topology;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
