"""FastAPI Routes for Token Logout, User Administration, Audit Logs & System Health (Phase 6.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.auth import (
    ADMIN_ROLES,
    ALL_ROLES,
    AUDIT_READ_ROLES,
    AuthenticatedReviewer,
    get_db,
    require_roles,
    revoke_token,
)
from app.schemas.admin import (
    AuditLogListResponse,
    LogoutResponse,
    SystemHealthResponse,
    UserCreateRequest,
    UserListResponse,
    UserOut,
    UserPasswordResetRequest,
    UserUpdateRequest,
)
from app.services.admin_users import (
    create_user_service,
    deactivate_user_service,
    get_system_health_service,
    get_user_service,
    list_audit_logs_service,
    list_users_service,
    reactivate_user_service,
    reset_user_password_service,
    update_user_service,
)

router = APIRouter(prefix="/api/v1", tags=["ACIS V6 Admin & Security"])


@router.post("/auth/logout", response_model=LogoutResponse)
def logout(
    reviewer: AuthenticatedReviewer = Depends(require_roles(*ALL_ROLES)),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """Revoke the caller's current bearer token."""
    revoke_token(
        db,
        jti=reviewer.jti,
        user_id=reviewer.user_id,
        revoked_by=reviewer.user_id,
        exp=reviewer.exp,
        reason="Explicit logout",
    )
    db.commit()
    return LogoutResponse(revoked=True, jti=reviewer.jti)


@router.get("/admin/users", response_model=UserListResponse)
def admin_list_users(
    role: str | None = Query(default=None, pattern="^(viewer|operator|gis_engineer|qa_approver|admin)$"),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserListResponse:
    """List user accounts without exposing password hashes."""
    return list_users_service(db, role=role, is_active=is_active, limit=limit, offset=offset)


@router.get("/admin/users/{user_id}", response_model=UserOut)
def admin_get_user(
    user_id: int,
    _: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Get user details without exposing password hashes."""
    return get_user_service(db, user_id)


@router.post("/admin/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def admin_create_user(
    payload: UserCreateRequest,
    actor: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Provision a new user account (admin only)."""
    out = create_user_service(db, payload, actor)
    db.commit()
    return out


@router.patch("/admin/users/{user_id}", response_model=UserOut)
def admin_update_user(
    user_id: int,
    payload: UserUpdateRequest,
    actor: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Update user role, email, or active status (enforces last-admin protection)."""
    out = update_user_service(db, user_id, payload, actor)
    db.commit()
    return out


@router.post("/admin/users/{user_id}/deactivate", response_model=UserOut)
def admin_deactivate_user(
    user_id: int,
    actor: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Deactivate a user account (enforces last-admin protection)."""
    out = deactivate_user_service(db, user_id, actor)
    db.commit()
    return out


@router.post("/admin/users/{user_id}/reactivate", response_model=UserOut)
def admin_reactivate_user(
    user_id: int,
    actor: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Reactivate a deactivated user account."""
    out = reactivate_user_service(db, user_id, actor)
    db.commit()
    return out


@router.post("/admin/users/{user_id}/reset-password", response_model=UserOut)
def admin_reset_password(
    user_id: int,
    payload: UserPasswordResetRequest,
    actor: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> UserOut:
    """Reset a user's password via scrypt hashing and record an immutable audit entry."""
    out = reset_user_password_service(db, user_id, payload, actor)
    db.commit()
    return out


@router.get("/admin/audit-logs", response_model=AuditLogListResponse)
def admin_audit_logs(
    action: str | None = Query(default=None, max_length=80),
    entity_type: str | None = Query(default=None, max_length=60),
    user_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: AuthenticatedReviewer = Depends(require_roles(*AUDIT_READ_ROLES)),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    """List immutable audit log records (`qa_approver` and `admin` only)."""
    return list_audit_logs_service(
        db,
        action=action,
        entity_type=entity_type,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/health", response_model=SystemHealthResponse)
def admin_system_health(
    _: AuthenticatedReviewer = Depends(require_roles(*ADMIN_ROLES)),
    db: Session = Depends(get_db),
) -> SystemHealthResponse:
    """Return system, database, PostGIS, and auth configuration health (`admin` only)."""
    return get_system_health_service(db)
