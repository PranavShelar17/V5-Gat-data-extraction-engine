"""Read-Only PostGIS Mapbox Vector Tile (MVT) Generation Service (ACIS V6 Subphase 6.3).

Guarantees:
- Strictly read-only SELECT queries; never modifies stored geometries.
- Uses GiST spatial index bounding-box filtering before ST_Transform / ST_AsMVTGeom.
- Strictly excludes `parcel_owners` PII.
"""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

ALLOWED_TILE_LAYERS = frozenset({"villages", "raw", "v1", "v2", "approved", "seams"})
MIN_TILE_ZOOM = 8
MAX_TILE_ZOOM = 20

_PARCEL_LAYER_FILTERS: dict[str, tuple[str, str]] = {
    "raw": ("g.stage = 'RAW_BHUNAKSHA'", "raw"),
    "v1": ("g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 1", "v1"),
    "v2": ("g.stage = 'CANDIDATE_ALIGNED' AND g.version_no = 2", "v2"),
    "approved": ("g.stage = 'HUMAN_APPROVED' AND g.is_current = TRUE", "approved"),
}


def validate_tile_coords(layer: str, z: int, x: int, y: int) -> None:
    """Validate allowlisted layer name and Web Mercator XYZ bounds."""
    if layer not in ALLOWED_TILE_LAYERS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported vector tile layer")
    if z < MIN_TILE_ZOOM or z > MAX_TILE_ZOOM:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Zoom level must be between {MIN_TILE_ZOOM} and {MAX_TILE_ZOOM}",
        )
    max_index = (1 << z) - 1
    if x < 0 or x > max_index or y < 0 or y > max_index:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Tile coordinates out of bounds")


def _simplification_tolerance_m(z: int) -> float:
    if z < 11:
        return 15.0
    if z < 13:
        return 4.0
    return 0.0


def generate_mvt_tile(
    db: Session,
    *,
    layer: str,
    z: int,
    x: int,
    y: int,
    village_id: int | None = None,
) -> bytes:
    """Generate a binary MVT protobuf tile for `(layer, z, x, y)` using PostGIS ST_AsMVT."""
    validate_tile_coords(layer, z, x, y)
    tol = _simplification_tolerance_m(z)
    params: dict[str, object] = {"z": int(z), "x": int(x), "y": int(y), "tol": float(tol)}
    village_clause = ""
    if village_id is not None:
        village_clause = " AND v.village_id = :village_id"
        params["village_id"] = int(village_id)

    if layer == "villages":
        v_filter = " AND v.village_id = :village_id" if village_id is not None else ""
        sql = f"""
        WITH bounds AS (
            SELECT ST_TileEnvelope(:z, :x, :y) AS env_3857,
                   ST_Transform(ST_TileEnvelope(:z, :x, :y), 4326) AS env_4326
        ),
        mvt_geom AS (
            SELECT
                v.village_id AS id,
                v.village_id,
                v.village_code,
                v.village_name_en,
                v.processing_status,
                'VILLAGE_BOUNDARY'::text AS layer_type,
                ST_AsMVTGeom(
                    CASE WHEN :tol > 0
                         THEN ST_SimplifyPreserveTopology(ST_Transform(v.bbox_geom, 3857), :tol)
                         ELSE ST_Transform(v.bbox_geom, 3857)
                    END,
                    b.env_3857,
                    4096,
                    64,
                    true
                ) AS geom
            FROM villages v
            CROSS JOIN bounds b
            WHERE v.bbox_geom IS NOT NULL
              AND v.bbox_geom && b.env_4326
              AND ST_Intersects(v.bbox_geom, b.env_4326)
              {v_filter}
        )
        SELECT COALESCE(ST_AsMVT(mvt_geom.*, 'villages', 4096, 'geom', 'id'), ''::bytea)
        FROM mvt_geom
        WHERE geom IS NOT NULL
        """
        raw_bytes = db.execute(text(sql), params).scalar_one()
        return bytes(raw_bytes or b"")

    if layer == "seams":
        s_filter = (
            " AND (vs.village_a_id = :village_id OR vs.village_b_id = :village_id)"
            if village_id is not None
            else ""
        )
        sql = f"""
        WITH bounds AS (
            SELECT ST_TileEnvelope(:z, :x, :y) AS env_3857,
                   ST_Transform(ST_TileEnvelope(:z, :x, :y), 32643) AS env_utm
        ),
        mvt_geom AS (
            SELECT
                vs.seam_id AS id,
                vs.seam_id,
                va.village_name_en AS village_a_name,
                vb.village_name_en AS village_b_name,
                vs.reconciliation_status,
                COALESCE(vs.overlap_ha::float8, 0.0) AS overlap_ha,
                COALESCE(vs.mismatch_m::float8, 0.0) AS mismatch_m,
                ST_AsMVTGeom(
                    ST_Transform(vs.shared_geom_utm, 3857),
                    b.env_3857,
                    4096,
                    64,
                    true
                ) AS geom
            FROM village_seams vs
            JOIN villages va ON va.village_id = vs.village_a_id
            JOIN villages vb ON vb.village_id = vs.village_b_id
            CROSS JOIN bounds b
            WHERE vs.shared_geom_utm IS NOT NULL
              AND vs.shared_geom_utm && b.env_utm
              AND ST_Intersects(vs.shared_geom_utm, b.env_utm)
              {s_filter}
        )
        SELECT COALESCE(ST_AsMVT(mvt_geom.*, 'seams', 4096, 'geom', 'id'), ''::bytea)
        FROM mvt_geom
        WHERE geom IS NOT NULL
        """
        raw_bytes = db.execute(text(sql), params).scalar_one()
        return bytes(raw_bytes or b"")

    stage_predicate, mvt_layer_name = _PARCEL_LAYER_FILTERS[layer]
    sql = f"""
    WITH bounds AS (
        SELECT ST_TileEnvelope(:z, :x, :y) AS env_3857,
               ST_Transform(ST_TileEnvelope(:z, :x, :y), 4326) AS env_4326
    ),
    mvt_geom AS (
        SELECT
            p.parcel_id AS id,
            p.parcel_id,
            p.gat_no,
            p.parcel_kind,
            v.village_id,
            v.village_code,
            v.village_name_en,
            g.stage,
            g.version_no,
            g.is_current,
            g.area_sqm::float8 AS area_sqm,
            g.review_status,
            g.source_authority,
            ST_AsMVTGeom(
                CASE WHEN :tol > 0
                     THEN ST_SimplifyPreserveTopology(ST_Transform(g.geom_wgs84, 3857), :tol)
                     ELSE ST_Transform(g.geom_wgs84, 3857)
                END,
                b.env_3857,
                4096,
                64,
                true
            ) AS geom
        FROM parcel_geometry_versions g
        JOIN parcels p ON p.parcel_id = g.parcel_id AND p.is_active = TRUE
        JOIN villages v ON v.village_id = p.village_id
        CROSS JOIN bounds b
        WHERE {stage_predicate}
          AND g.geom_wgs84 && b.env_4326
          AND ST_Intersects(g.geom_wgs84, b.env_4326)
          {village_clause}
    )
    SELECT COALESCE(ST_AsMVT(mvt_geom.*, :mvt_layer, 4096, 'geom', 'id'), ''::bytea)
    FROM mvt_geom
    WHERE geom IS NOT NULL
    """
    params["mvt_layer"] = mvt_layer_name
    raw_bytes = db.execute(text(sql), params).scalar_one()
    return bytes(raw_bytes or b"")


def get_village_bounds_wgs84(db: Session, village_id: int) -> dict:
    """Return WGS84 bounding box `[minLon, minLat, maxLon, maxLat]` for a village."""
    row = db.execute(
        text(
            """
            SELECT village_id, village_code, village_name_en,
                   ST_XMin(bbox_geom) AS min_lon, ST_YMin(bbox_geom) AS min_lat,
                   ST_XMax(bbox_geom) AS max_lon, ST_YMax(bbox_geom) AS max_lat
            FROM villages
            WHERE village_id = :vid AND bbox_geom IS NOT NULL
            """
        ),
        {"vid": int(village_id)},
    ).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Village bounds not found")
    return {
        "village_id": int(row["village_id"]),
        "village_code": str(row["village_code"]),
        "village_name_en": str(row["village_name_en"]),
        "bbox": [float(row["min_lon"]), float(row["min_lat"]), float(row["max_lon"]), float(row["max_lat"])],
    }
