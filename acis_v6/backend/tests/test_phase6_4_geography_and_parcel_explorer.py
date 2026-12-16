"""Subphase 6.4 Geography & Parcel Explorer API Verification Tests."""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import text

from app.core.auth import clear_revoked_token_cache, create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.governance import User


def _asgi_get(path: str, *, headers: dict[str, str] | None = None) -> tuple[int, dict]:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    route_path, q_str = path.split("?", 1) if "?" in path else (path, "")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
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
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return status_code, json.loads(b"".join(chunks).decode("utf-8"))


def test_geography_village_search_and_parcel_detail_read_only():
    clear_revoked_token_cache()
    st_unauth, _ = _asgi_get("/api/v1/geography/tree")
    assert st_unauth == 401

    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush
        try:
            viewer = User(
                username="p64_viewer",
                email="p64_viewer@example.local",
                password_hash=hash_password("ExplorerPass_123!", min_length=8),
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

            # 1. Geography tree + village search
            st_geo, geo = _asgi_get("/api/v1/geography/tree?limit=10&offset=0", headers=hdr)
            assert st_geo == 200
            assert geo["data_source"] == "LIVE_POSTGRESQL"
            assert geo["total_matching_villages"] == 117
            assert len(geo["districts"]) >= 1
            assert len(geo["talukas"]) >= 1
            assert len(geo["villages"]) == 10
            assert geo["pii_excluded"] is True

            st_vs, vs = _asgi_get("/api/v1/geography/tree?village_search=Malegaon", headers=hdr)
            assert st_vs == 200
            assert any("Malegaon" in v["village_name_en"] for v in vs["villages"])

            # 2. Village detail + 404 check
            vid = vs["villages"][0]["village_id"]
            st_vd, vd = _asgi_get(f"/api/v1/villages/{vid}", headers=hdr)
            assert st_vd == 200
            assert vd["epistemic_status"] == "UNVERIFIED_NO_GCP"
            assert vd["human_approved"] == 0
            assert vd["verified_parcels"] == 0

            st_v404, _ = _asgi_get("/api/v1/villages/99999999", headers=hdr)
            assert st_v404 == 404

            # 3. Gat search across villages (ambiguous_across_villages) & SQLi safety
            st_ps, ps = _asgi_get("/api/v1/parcels/search?gat_no=1&limit=20", headers=hdr)
            assert st_ps == 200
            assert ps["ambiguous_across_villages"] is True
            assert ps["pii_excluded"] is True
            assert "holder_name" not in json.dumps(ps)

            st_sqli, sqli = _asgi_get("/api/v1/parcels/search?gat_no=' OR 1=1 --", headers=hdr)
            assert st_sqli == 200 and sqli["total_matching"] == 0

            # 4. Parcel detail with version lineage, adjacencies, quality/topology
            pid = db.execute(
                text("SELECT parcel_a_id FROM parcel_adjacencies LIMIT 1")
            ).scalar_one()
            st_pd, pd = _asgi_get(f"/api/v1/parcels/{pid}/detail", headers=hdr)
            assert st_pd == 200
            assert pd["parcel_id"] == int(pid)
            assert pd["pii_excluded"] is True
            assert len(pd["versions"]) >= 1
            assert len(pd["adjacencies"]) >= 1
            assert "holder_name" not in json.dumps(pd)
            assert "khata_no" not in json.dumps(pd)

            st_p404, _ = _asgi_get("/api/v1/parcels/999999999/detail", headers=hdr)
            assert st_p404 == 404
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
