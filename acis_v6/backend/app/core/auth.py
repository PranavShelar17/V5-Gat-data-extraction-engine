"""Role-Based Authentication & Signed Bearer Token Utilities (ACIS V6 Phase 5.8 + 6.1 Hardened).

Uses Python stdlib `hashlib.scrypt` + HMAC-SHA256 signed tokens with `jti` revocation support.
Enforces strict role separation:
- Read / dashboard / comparison: `viewer`, `operator`, `gis_engineer`, `qa_approver`, `admin`
- Reject / request investigation: `operator`, `gis_engineer`, `qa_approver`, `admin`
- Approve & promote / Pin GCP / Rollback: `gis_engineer`, `qa_approver`, `admin`
- Audit-log reading: `qa_approver`, `admin`
- User administration & system health: `admin`
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Iterator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import inspect as sa_inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import session_scope
from app.models.governance import AuditLog, User


def get_db() -> Iterator[Session]:
    """Yield a transactional SQLAlchemy session for FastAPI endpoints."""
    with session_scope() as session:
        yield session


ALL_ROLES = frozenset({"viewer", "operator", "gis_engineer", "qa_approver", "admin"})
TRIAGE_ROLES = frozenset({"operator", "gis_engineer", "qa_approver", "admin"})
APPROVAL_ROLES = frozenset({"gis_engineer", "qa_approver", "admin"})
AUDIT_READ_ROLES = frozenset({"qa_approver", "admin"})
ADMIN_ROLES = frozenset({"admin"})

DEV_DEFAULT_AUTH_SECRET = "acis_v6_local_dev_hmac_key_change_in_prod"
_MIN_PROD_SECRET_LEN = 32
_bearer = HTTPBearer(auto_error=False)
_REVOKED_JTI_LOCK = threading.Lock()
_REVOKED_JTI_CACHE: dict[str, int] = {}


@dataclass(frozen=True)
class AuthenticatedReviewer:
    """Verified active reviewer identity extracted from signed token & live `users` table."""

    user_id: int
    username: str
    role: str
    jti: str = ""
    exp: int = 0


def resolve_auth_secret(
    secret: str | None = None,
    *,
    environment: str | None = None,
) -> str:
    """Resolve the HMAC signing secret, failing closed outside `local_dev`."""
    if secret is not None:
        if not secret or len(secret) < 16:
            raise RuntimeError("Explicit auth secret must be at least 16 characters")
        return secret

    settings = get_settings()
    env = (environment or os.environ.get("ENVIRONMENT") or settings.environment or "local_dev").strip().lower()
    env_secret = os.environ.get("ACIS_AUTH_SECRET")
    if env_secret is None and settings.auth_secret is not None:
        env_secret = settings.auth_secret.get_secret_value()
    candidate = (env_secret or "").strip()

    if env == "local_dev":
        return candidate if candidate else DEV_DEFAULT_AUTH_SECRET

    if not candidate:
        raise RuntimeError(
            f"ACIS_AUTH_SECRET is required when ENVIRONMENT={env!r}; refusing dev-secret fallback"
        )
    if candidate == DEV_DEFAULT_AUTH_SECRET:
        raise RuntimeError(
            f"ACIS_AUTH_SECRET must not use the development default when ENVIRONMENT={env!r}"
        )
    if len(candidate) < _MIN_PROD_SECRET_LEN:
        raise RuntimeError(
            f"ACIS_AUTH_SECRET must be at least {_MIN_PROD_SECRET_LEN} characters when ENVIRONMENT={env!r}"
        )
    return candidate


def validate_startup_auth_config() -> None:
    """Validate authentication configuration at application startup without logging secrets."""
    resolve_auth_secret()


def hash_password(plain_password: str, *, min_length: int = 4) -> str:
    """Hash a password using scrypt with a 16-byte cryptographic random salt."""
    if not plain_password or len(plain_password) < min_length:
        raise ValueError(f"Password must be at least {min_length} characters")
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(plain_password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a password against a stored `scrypt$salt$hash` string in constant time."""
    try:
        scheme, salt, hex_dk = stored_hash.split("$", 2)
        if scheme != "scrypt" or not salt or not hex_dk:
            return False
        dk = hashlib.scrypt(plain_password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(dk.hex(), hex_dk)
    except Exception:
        return False


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(txt: str) -> bytes:
    pad = "=" * (-len(txt) % 4)
    return base64.urlsafe_b64decode(txt + pad)


def create_access_token(
    user_id: int,
    username: str,
    role: str,
    *,
    ttl_seconds: int = 3600,
    secret: str | None = None,
    jti: str | None = None,
) -> str:
    """Create a signed HMAC-SHA256 bearer token with unique `jti`."""
    signing_key = resolve_auth_secret(secret)
    now = int(time.time())
    token_jti = jti or secrets.token_hex(16)
    payload = {
        "sub": int(user_id),
        "username": str(username),
        "role": str(role),
        "jti": token_jti,
        "iat": now,
        "exp": now + int(ttl_seconds),
    }
    body = _b64u_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64u_encode(hmac.new(signing_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_access_token(token: str, *, secret: str | None = None) -> dict:
    """Verify signature and expiration of a bearer token without leaking secret details."""
    signing_key = resolve_auth_secret(secret)
    try:
        body, sig = token.split(".", 1)
        expected_sig = _b64u_encode(hmac.new(signing_key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("signature mismatch")
        payload = json.loads(_b64u_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("expired")
        if "sub" not in payload or "role" not in payload:
            raise ValueError("missing claims")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def _has_token_revocations_table(db: Session) -> bool:
    try:
        bind = db.get_bind()
        return bool(sa_inspect(bind).has_table("token_revocations"))
    except Exception:
        return False


def revoke_token(
    db: Session,
    *,
    jti: str,
    user_id: int,
    revoked_by: int,
    exp: int,
    reason: str = "User logout",
) -> None:
    """Revoke a token by `jti` using `token_revocations` if migrated, plus `audit_logs` & cache."""
    if not jti:
        return
    now = int(time.time())
    with _REVOKED_JTI_LOCK:
        stale = [k for k, v in _REVOKED_JTI_CACHE.items() if v < now]
        for k in stale:
            _REVOKED_JTI_CACHE.pop(k, None)
        _REVOKED_JTI_CACHE[jti] = int(exp)

    if _has_token_revocations_table(db):
        db.execute(
            text(
                "INSERT INTO token_revocations (jti, user_id, revoked_by, reason, expires_at) "
                "VALUES (:jti, :uid, :rby, :reason, :exp_dt) ON CONFLICT (jti) DO NOTHING"
            ),
            {
                "jti": jti,
                "uid": int(user_id),
                "rby": int(revoked_by),
                "reason": reason[:120],
                "exp_dt": datetime.fromtimestamp(int(exp), tz=timezone.utc),
            },
        )

    db.add(
        AuditLog(
            user_id=int(revoked_by),
            action="TOKEN_REVOKED",
            entity_type="auth_token",
            entity_id=jti,
            metadata_json={"target_user_id": int(user_id), "reason": reason[:120]},
        )
    )
    db.flush()


def is_token_revoked(db: Session, jti: str) -> bool:
    """Check whether a token `jti` has been revoked."""
    if not jti:
        return False
    now = int(time.time())
    with _REVOKED_JTI_LOCK:
        exp_ts = _REVOKED_JTI_CACHE.get(jti)
        if exp_ts is not None and exp_ts >= now:
            return True

    if _has_token_revocations_table(db):
        hit = db.execute(
            text("SELECT 1 FROM token_revocations WHERE jti = :jti LIMIT 1"),
            {"jti": jti},
        ).scalar_one_or_none()
        if hit is not None:
            return True

    audit_hit = db.execute(
        select(AuditLog.audit_id)
        .where(AuditLog.entity_type == "auth_token", AuditLog.entity_id == jti, AuditLog.action == "TOKEN_REVOKED")
        .limit(1)
    ).scalar_one_or_none()
    return audit_hit is not None


def clear_revoked_token_cache() -> None:
    """Clear in-process revocation cache (used by isolated test fixtures)."""
    with _REVOKED_JTI_LOCK:
        _REVOKED_JTI_CACHE.clear()


def get_current_reviewer(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AuthenticatedReviewer:
    """Authenticate caller via Bearer token and verify revocation & live active user in PostgreSQL."""
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(creds.credentials)
    jti = str(payload.get("jti") or "")
    if jti and is_token_revoked(db, jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")

    uid = int(payload["sub"])
    user = db.get(User, uid)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account missing or inactive")
    if str(user.role) != str(payload.get("role")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token role no longer matches active account")

    return AuthenticatedReviewer(
        user_id=int(user.user_id),
        username=str(user.username),
        role=str(user.role),
        jti=jti,
        exp=int(payload.get("exp", 0)),
    )


def require_roles(*allowed_roles: str):
    """FastAPI dependency enforcing RBAC role membership."""
    allowed = frozenset(allowed_roles)

    def _checker(reviewer: AuthenticatedReviewer = Depends(get_current_reviewer)) -> AuthenticatedReviewer:
        if reviewer.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this operation",
            )
        return reviewer

    return _checker
