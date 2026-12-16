"""Subphase 6.2 Read-Only Executive Dashboard API Tests."""

from __future__ import annotations

import asyncio
import json

from app.core.auth import clear_revoked_token_cache, create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.governance import User


def _asgi_call(method: str, path: str, *, headers: dict[str, str] | None = None) -> tuple[int, dict | str]:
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
    sent_body = False
    status_code = 500
    resp_chunks: list[bytes] = []
    resp_headers: dict[str, str] = {}

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
            for hk, hv in msg.get("headers", []):
                resp_headers[hk.decode("ascii").lower()] = hv.decode("utf-8")
        elif msg["type"] == "http.response.body":
            resp_chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    raw_out = b"".join(resp_chunks).decode("utf-8")
    if "application/json" in resp_headers.get("content-type", ""):
        return status_code, json.loads(raw_out)
    return status_code, raw_out


def test_executive_dashboard_summary_live_and_epistemic():
    clear_revoked_token_cache()
    # Unauthenticated access must fail with 401
    st_unauth, _ = _asgi_call("GET", "/api/v1/dashboard/summary")
    assert st_unauth == 401

    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush
        try:
            viewer = User(
                username="p62_viewer",
                email="p62_viewer@example.local",
                password_hash=hash_password("ViewerPass_1234!", min_length=8),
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

            st, body = _asgi_call("GET", "/api/v1/dashboard/summary", headers=hdr)
            assert st == 200
            assert body["data_source"] == "LIVE_POSTGRESQL"
            assert body["epistemic_status"] == "UNVERIFIED_NO_GCP"
            assert body["total_villages"] == 117
            assert body["raw_parcel_count"] == 51922
            assert body["candidate_v1_count"] == 51922
            assert body["candidate_v2_count"] == 531
            assert body["human_approved_count"] == 0
            assert body["verified_parcel_count"] == 0
            assert body["pending_reviews"] == 6829
            assert body["seam_conflicts_count"] == 75
            assert body["rtk_survey_gcp_count"] == 0
            assert body["visual_gcp_count"] == 139
            assert body["pii_excluded"] is True
            assert len(body["villages"]) == 117
            assert "holder_name" not in json.dumps(body)

            # Filter by status=HAS_SEAM_CONFLICT
            st_f, body_f = _asgi_call("GET", "/api/v1/dashboard/summary?status_filter=HAS_SEAM_CONFLICT", headers=hdr)
            assert st_f == 200
            assert all(v["seam_conflicts"] > 0 for v in body_f["villages"])
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
