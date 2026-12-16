"""Subphase 6.1 Security Hardening, User Administration & 5-Role RBAC Matrix Tests."""

from __future__ import annotations

import asyncio
import json
import os

import pytest
from sqlalchemy import text

from app.core.auth import (
    DEV_DEFAULT_AUTH_SECRET,
    clear_revoked_token_cache,
    create_access_token,
    get_db,
    hash_password,
    resolve_auth_secret,
    verify_password,
)
from app.database.session import session_scope
from app.main import app
from app.models.governance import AuditLog, User


def _asgi_call(
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict | None = None,
) -> tuple[int, dict | str]:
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

    sent_body = False
    status_code = 500
    resp_chunks: list[bytes] = []
    resp_headers: dict[str, str] = {}

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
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


def test_production_secret_hardening(monkeypatch):
    monkeypatch.delenv("ACIS_AUTH_SECRET", raising=False)
    # local_dev still permits explicit dev fallback
    assert resolve_auth_secret(environment="local_dev") == DEV_DEFAULT_AUTH_SECRET

    # production must fail closed when secret missing, dev-default, or too short
    with pytest.raises(RuntimeError, match="ACIS_AUTH_SECRET is required"):
        resolve_auth_secret(environment="production")

    monkeypatch.setenv("ACIS_AUTH_SECRET", DEV_DEFAULT_AUTH_SECRET)
    with pytest.raises(RuntimeError, match="development default"):
        resolve_auth_secret(environment="production")

    monkeypatch.setenv("ACIS_AUTH_SECRET", "too_short_secret")
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        resolve_auth_secret(environment="production")

    strong = "prod_secret_at_least_32_characters_long_987654321"
    monkeypatch.setenv("ACIS_AUTH_SECRET", strong)
    assert resolve_auth_secret(environment="production") == strong


def test_five_role_rbac_and_admin_security_isolated():
    clear_revoked_token_cache()
    with session_scope() as db:
        savepoint = db.begin_nested()
        orig_commit = db.commit
        db.commit = db.flush  # keep all endpoint writes inside the rollback-only savepoint
        try:
            roles_to_users: dict[str, User] = {}
            for role in ("viewer", "operator", "gis_engineer", "qa_approver", "admin"):
                u = User(
                    username=f"p61_{role}",
                    email=f"p61_{role}@example.local",
                    password_hash=hash_password(f"Pass_{role}_1234!", min_length=8),
                    role=role,
                    is_active=True,
                )
                db.add(u)
                roles_to_users[role] = u
            db.flush()

            def _override_get_db():
                yield db

            app.dependency_overrides[get_db] = _override_get_db

            tokens = {
                role: create_access_token(int(u.user_id), u.username, u.role)
                for role, u in roles_to_users.items()
            }
            hdrs = {role: {"Authorization": f"Bearer {tok}"} for role, tok in tokens.items()}

            # 1. Invalid credentials & missing token
            st, bad_login = _asgi_call(
                "POST",
                "/api/v1/auth/login",
                json_body={"username": "p61_admin", "password": "WrongPassword99"},
            )
            assert st == 401
            assert "scrypt" not in json.dumps(bad_login)

            st, _ = _asgi_call("GET", "/api/v1/admin/users")
            assert st == 401

            # 2. Expired & tampered tokens
            expired_tok = create_access_token(
                int(roles_to_users["admin"].user_id), "p61_admin", "admin", ttl_seconds=-10
            )
            st, _ = _asgi_call("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"})
            assert st == 401

            tampered_tok = tokens["admin"][:-4] + "AAAA"
            st, _ = _asgi_call("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"})
            assert st == 401

            # 3. 5-Role RBAC Matrix across Admin, Audit Logs, Health, Review Dashboard
            for role in ("viewer", "operator", "gis_engineer", "qa_approver", "admin"):
                st, me_body = _asgi_call("GET", "/api/v1/auth/me", headers=hdrs[role])
                assert st == 200 and me_body["role"] == role

                st, _ = _asgi_call("GET", "/api/v1/review/dashboard", headers=hdrs[role])
                assert st == 200

                st_users, _ = _asgi_call("GET", "/api/v1/admin/users", headers=hdrs[role])
                assert st_users == (200 if role == "admin" else 403)

                st_health, health_body = _asgi_call("GET", "/api/v1/admin/health", headers=hdrs[role])
                assert st_health == (200 if role == "admin" else 403)
                if role == "admin":
                    assert health_body["database_connected"] is True
                    assert "password" not in json.dumps(health_body).lower()

                st_audit, _ = _asgi_call("GET", "/api/v1/admin/audit-logs", headers=hdrs[role])
                assert st_audit == (200 if role in ("qa_approver", "admin") else 403)

                # Privilege escalation: non-admin cannot create admin user
                st_create, _ = _asgi_call(
                    "POST",
                    "/api/v1/admin/users",
                    headers=hdrs[role],
                    json_body={
                        "username": f"escalate_{role}",
                        "password": "StrongPass_1234!",
                        "role": "admin",
                    },
                )
                if role != "admin":
                    assert st_create == 403
                else:
                    assert st_create == 201

            # 4. Duplicate account prevention & invalid role validation
            st_dup, _ = _asgi_call(
                "POST",
                "/api/v1/admin/users",
                headers=hdrs["admin"],
                json_body={"username": "p61_viewer", "password": "StrongPass_1234!", "role": "viewer"},
            )
            assert st_dup == 409

            st_inv_role, _ = _asgi_call(
                "POST",
                "/api/v1/admin/users",
                headers=hdrs["admin"],
                json_body={"username": "badrole_user", "password": "StrongPass_1234!", "role": "superuser"},
            )
            assert st_inv_role == 422

            # 5. Last-admin protection: deactivate escalate_admin (now 1 admin left), then block deactivating last admin
            esc_user = db.query(User).filter(User.username == "escalate_admin").one()
            st_deact_esc, _ = _asgi_call(
                "POST", f"/api/v1/admin/users/{esc_user.user_id}/deactivate", headers=hdrs["admin"]
            )
            assert st_deact_esc == 200

            st_last, last_body = _asgi_call(
                "POST",
                f"/api/v1/admin/users/{roles_to_users['admin'].user_id}/deactivate",
                headers=hdrs["admin"],
            )
            assert st_last == 409
            assert "last active administrator" in last_body["detail"]

            # 6. Password reset & login with new password; no password_hash leaked
            viewer_id = int(roles_to_users["viewer"].user_id)
            st_rst, rst_body = _asgi_call(
                "POST",
                f"/api/v1/admin/users/{viewer_id}/reset-password",
                headers=hdrs["admin"],
                json_body={"new_password": "NewViewerPass_999!", "reason": "Scheduled security rotation"},
            )
            assert st_rst == 200
            assert "password_hash" not in rst_body

            st_login_ok, login_ok = _asgi_call(
                "POST",
                "/api/v1/auth/login",
                json_body={"username": "p61_viewer", "password": "NewViewerPass_999!"},
            )
            assert st_login_ok == 200 and login_ok["role"] == "viewer"

            # 7. Token revocation via /auth/logout
            viewer_tok = login_ok["access_token"]
            st_out, out_body = _asgi_call(
                "POST", "/api/v1/auth/logout", headers={"Authorization": f"Bearer {viewer_tok}"}
            )
            assert st_out == 200 and out_body["revoked"] is True

            st_after_out, _ = _asgi_call(
                "GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {viewer_tok}"}
            )
            assert st_after_out == 401

            # 8. Inactive user token rejection
            op_id = int(roles_to_users["operator"].user_id)
            st_deact_op, _ = _asgi_call(
                "POST", f"/api/v1/admin/users/{op_id}/deactivate", headers=hdrs["admin"]
            )
            assert st_deact_op == 200
            st_inact, _ = _asgi_call("GET", "/api/v1/auth/me", headers=hdrs["operator"])
            assert st_inact == 401

            # 9. SQL injection resistance & AuditLog immutability
            st_sqli, sqli_body = _asgi_call(
                "GET",
                "/api/v1/admin/audit-logs?action=' OR 1=1 --",
                headers=hdrs["qa_approver"],
            )
            assert st_sqli == 200 and sqli_body["total_matching"] == 0

            st_del_audit, _ = _asgi_call("DELETE", "/api/v1/admin/audit-logs", headers=hdrs["admin"])
            assert st_del_audit == 405
        finally:
            app.dependency_overrides.clear()
            clear_revoked_token_cache()
            db.commit = orig_commit
            savepoint.rollback()
            db.rollback()
