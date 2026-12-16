"""Subphase 6.3 PostGIS Vector Tile (MVT) & Spatial Index Verification Tests."""

from __future__ import annotations

import asyncio
import json
import math
import time

from sqlalchemy import text

from app.core.auth import clear_revoked_token_cache, create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.governance import User


def _lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[int, int]:
    lat_rad = math.radians(lat)
    n = 1 << z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return x, y


def _asgi_bytes(method: str, path: str, *, headers: dict[str, str] | None = None) -> tuple[int, bytes, dict[str, str]]:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    route_path, q_str = path.split("?", 1) if "?" in path else (path, "")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": route_path,
        "raw_path": route_path.encode("ascii"),
        "query_string": q_str.encode("ascii"),
        "headers": raw_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    sent = False
    status_code = 500
    chunks: list[bytes] = []
    resp_headers: dict[str, str] = {}

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
            for hk, hv in msg.get("headers", []):
                resp_headers[hk.decode("ascii").lower()] = hv.decode("utf-8")
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return status_code, b"".join(chunks), resp_headers


def test_vector_tile_auth_validation_mvt_and_index_plan():
    clear_revoked_token_cache()
    # 1. Unauthenticated rejected
    st_unauth, _, _ = _asgi_bytes("GET", "/api/v1/tiles/raw/14/11583/7221.mvt")
    assert st_unauth == 401

    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush
        try:
            viewer = User(
                username="p63_viewer",
                email="p63_viewer@example.local",
                password_hash=hash_password("TileViewer_1234!", min_length=8),
                role="viewer",
                is_active=True,
            )
            db.add(viewer)
            db.flush()

            def _override_get_db():
                yield db

            app.dependency_overrides[get_db] = _override_get_db
            tok = create_access_token(int(viewer.user_id), viewer.username, viewer.role)
            hdr = {"Authorization": f"Bearer {tok}"}

            # 2. Invalid layer, zoom, and XYZ bounds
            for bad_path in (
                "/api/v1/tiles/parcel_owners/14/11583/7221.mvt",
                "/api/v1/tiles/' OR 1=1 --/14/11583/7221.mvt",
                "/api/v1/tiles/raw/7/10/10.mvt",
                "/api/v1/tiles/raw/21/10/10.mvt",
                "/api/v1/tiles/raw/14/999999/10.mvt",
            ):
                st_bad, _, _ = _asgi_bytes("GET", bad_path, headers=hdr)
                assert st_bad == 400

            # 3. Sample Baramati coordinate at z=14
            x14, y14 = _lonlat_to_tile(74.50256, 18.20853, 14)
            t0 = time.perf_counter()
            st_raw, raw_bytes, raw_hdrs = _asgi_bytes("GET", f"/api/v1/tiles/raw/14/{x14}/{y14}.mvt", headers=hdr)
            raw_ms = (time.perf_counter() - t0) * 1000.0
            assert st_raw == 200
            assert raw_hdrs["content-type"] == "application/vnd.mapbox-vector-tile"
            assert raw_hdrs["x-acis-pii-excluded"] == "true"
            assert len(raw_bytes) > 50
            assert b"holder_name" not in raw_bytes
            assert raw_ms < 2000.0

            # Also verify .pbf alias, v1, villages, and empty approved
            st_pbf, pbf_bytes, _ = _asgi_bytes("GET", f"/api/v1/tiles/v1/14/{x14}/{y14}.pbf", headers=hdr)
            assert st_pbf == 200 and len(pbf_bytes) > 50

            st_vil, vil_bytes, _ = _asgi_bytes("GET", f"/api/v1/tiles/villages/12/{x14 >> 2}/{y14 >> 2}.mvt", headers=hdr)
            assert st_vil == 200 and len(vil_bytes) > 20

            st_app, app_bytes, _ = _asgi_bytes("GET", f"/api/v1/tiles/approved/14/{x14}/{y14}.mvt", headers=hdr)
            assert st_app == 200 and app_bytes == b""

            # 4. Empty ocean tile
            st_empty, empty_bytes, _ = _asgi_bytes("GET", "/api/v1/tiles/raw/14/0/0.mvt", headers=hdr)
            assert st_empty == 200 and empty_bytes == b""

            # 5. Village bounds endpoint
            vid = db.execute(text("SELECT village_id FROM villages ORDER BY village_id LIMIT 1")).scalar_one()
            st_bnd, bnd_bytes, _ = _asgi_bytes("GET", f"/api/v1/tiles/villages/{vid}/bounds", headers=hdr)
            assert st_bnd == 200
            bnd = json.loads(bnd_bytes.decode("utf-8"))
            assert len(bnd["bbox"]) == 4 and bnd["bbox"][0] < bnd["bbox"][2]

            # 6. Verify PostGIS uses index scan (not sequential full-table scan on parcel_geometry_versions)
            plan = db.execute(
                text(
                    """
                    EXPLAIN (FORMAT TEXT)
                    WITH bounds AS (
                        SELECT ST_Transform(ST_TileEnvelope(14, :x, :y), 4326) AS env_4326
                    )
                    SELECT g.geom_version_id
                    FROM parcel_geometry_versions g, bounds b
                    WHERE g.stage = 'RAW_BHUNAKSHA'
                      AND g.geom_wgs84 && b.env_4326
                      AND ST_Intersects(g.geom_wgs84, b.env_4326)
                    """
                ),
                {"x": x14, "y": y14},
            ).scalars().all()
            plan_txt = "\n".join(plan)
            assert "Index" in plan_txt
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
