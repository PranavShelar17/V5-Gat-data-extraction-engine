"""Role-Based Authentication & Signed Bearer Token Utilities (ACIS V6 Phase 5.8).

Uses Python stdlib `hashlib.scrypt` + HMAC-SHA256 signed tokens so zero unpinned external
crypto dependencies are required. Enforces strict role separation:
- Read / dashboard / comparison: `viewer`, `operator`, `gis_engineer`, `qa_approver`, `admin`
- Reject / request investigation: `operator`, `gis_engineer`, `qa_approver`, `admin`
- Approve & promote / Pin GCP / Rollback: `gis_engineer`, `qa_approver`, `admin`
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import secrets
import time

from typing import Iterator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database.session import session_scope
from app.models.governance import User


def get_db() -> Iterator[Session]:
    """Yield a transactional SQLAlchemy session for FastAPI endpoints."""
    with session_scope() as session:
        yield session

ALL_ROLES = frozenset({"viewer", "operator", "gis_engineer", "qa_approver", "admin"})
TRIAGE_ROLES = frozenset({"operator", "gis_engineer", "qa_approver", "admin"})
APPROVAL_ROLES = frozenset({"gis_engineer", "qa_approver", "admin"})

_DEFAULT_DEV_SECRET = os.environ.get("ACIS_AUTH_SECRET", "acis_v6_local_dev_hmac_key_change_in_prod")
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedReviewer:
    """Verified active reviewer identity extracted from signed token & live `users` table."""

    user_id: int
    username: str
    role: str


def hash_password(plain_password: str) -> str:
    """Hash a password using scrypt with a 16-byte cryptographic random salt."""
    if not plain_password or len(plain_password) < 4:
        raise ValueError("Password must be at least 4 characters")
    salt = secrets.token_hex(16)
    dk = hashlib.scrypt(plain_password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a password against a stored `scrypt$salt$hash` string in constant time."""
    try:
        scheme, salt, hex_dk = stored_hash.split("$", 2)
        if scheme != "scrypt":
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
    secret: str = _DEFAULT_DEV_SECRET,
) -> str:
    """Create a signed HMAC-SHA256 bearer token."""
    now = int(time.time())
    payload = {"sub": int(user_id), "username": str(username), "role": str(role), "iat": now, "exp": now + ttl_seconds}
    body = _b64u_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64u_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_access_token(token: str, *, secret: str = _DEFAULT_DEV_SECRET) -> dict:
    """Verify signature and expiration of a bearer token."""
    try:
        body, sig = token.split(".", 1)
        expected_sig = _b64u_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64u_decode(body).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        ) from exc


def get_current_reviewer(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AuthenticatedReviewer:
    """Authenticate caller via Bearer token and verify live active user in PostgreSQL."""
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(creds.credentials)
    uid = int(payload["sub"])
    user = db.get(User, uid)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account missing or inactive")
    return AuthenticatedReviewer(user_id=int(user.user_id), username=str(user.username), role=str(user.role))


def require_roles(*allowed_roles: str):
    """FastAPI dependency enforcing RBAC role membership."""
    allowed = frozenset(allowed_roles)

    def _checker(reviewer: AuthenticatedReviewer = Depends(get_current_reviewer)) -> AuthenticatedReviewer:
        if reviewer.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {reviewer.role!r} is not authorized; requires one of {sorted(allowed)}",
            )
        return reviewer

    return _checker
