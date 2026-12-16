"""Subphase 6.5 Review Workbench Config, GCP Summary & Production Guard Tests."""

from __future__ import annotations

import asyncio
import json

from sqlalchemy import text

from app.core.auth import clear_revoked_token_cache, create_access_token, get_db, hash_password
from app.database.session import session_scope
from app.main import app
from app.models.governance import User


def _asgi_call(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict | None = None,
) -> tuple[int, dict]:
    raw_headers = [(b"host", b"testserver")]
    for k, v in (headers or {}).items():
        raw_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))
    body_bytes = b""
    if json_body is not None:
        body_bytes = json.dumps(json_body).encode("utf-8")
        raw_headers.append((b"content-type", b"application/json"))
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

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = int(msg["status"])
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return status_code, json.loads(b"".join(chunks).decode("utf-8"))


def test_review_config_gcp_summary_and_production_action_guard(monkeypatch):
    clear_revoked_token_cache()
    monkeypatch.delenv("ACIS_REVIEW_DECISIONS_ENABLED", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    assert _asgi_call("GET", "/api/v1/review/config")[0] == 401
    assert _asgi_call("GET", "/api/v1/review/gcp-summary")[0] == 401

    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush
        try:
            admin = User(
                username="p65_admin",
                email="p65_admin@example.local",
                password_hash=hash_password("ReviewAdmin_123!", min_length=8),
                role="admin",
                is_active=True,
            )
            db.add(admin)
            db.flush()

            def _override_get_db():
                yield db

            app.dependency_overrides[get_db] = _override_get_db
            tok = create_access_token(int(admin.user_id), admin.username, admin.role)
            hdr = {"Authorization": f"Bearer {tok}"}

            # 1. Config reports disabled by default
            st_cfg, cfg = _asgi_call("GET", "/api/v1/review/config", headers=hdr)
            assert st_cfg == 200
            assert cfg["review_decisions_enabled"] is False
            assert "disabled in this environment" in cfg["restriction_notice"]

            # 2. GCP summary strictly separates visual vs RTK (0 RTK, 139 visual)
            st_gcp, gcp = _asgi_call("GET", "/api/v1/review/gcp-summary", headers=hdr)
            assert st_gcp == 200
            assert gcp["rtk_survey_count"] == 0
            assert gcp["visual_reference_count"] == 139
            assert gcp["eligible_validate_count"] == 0
            assert gcp["rmse_m"] is None and gcp["p95_error_m"] is None

            # 3. Live Baramati review action & rollback are hard-blocked (403) even for admin
            live_rid = db.execute(
                text("SELECT review_id FROM human_reviews WHERE decision='PENDING' AND parcel_id IS NOT NULL LIMIT 1")
            ).scalar_one()
            st_blk, blk_body = _asgi_call(
                "POST",
                f"/api/v1/review/items/{live_rid}/action",
                headers=hdr,
                json_body={"action": "REJECT", "reason": "Should be blocked in production"},
            )
            assert st_blk == 403
            assert "disabled in this environment" in blk_body["detail"]

            st_rb_blk, _ = _asgi_call(
                "POST",
                f"/api/v1/review/items/{live_rid}/rollback",
                headers=hdr,
                json_body={"reason": "Should also be blocked"},
            )
            assert st_rb_blk == 403

            # 4. In ENVIRONMENT=production with valid secret, even non-Baramati IDs are blocked (403)
            monkeypatch.setenv("ACIS_AUTH_SECRET", "prod_test_secret_at_least_32_characters_long_123")
            monkeypatch.setenv("ENVIRONMENT", "production")
            prod_tok = create_access_token(int(admin.user_id), admin.username, admin.role)
            st_prod, _ = _asgi_call(
                "POST",
                f"/api/v1/review/items/{live_rid}/action",
                headers={"Authorization": f"Bearer {prod_tok}"},
                json_body={"action": "APPROVE", "selected_version_no": 1, "reason": "Blocked in prod"},
            )
            assert st_prod == 403
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
