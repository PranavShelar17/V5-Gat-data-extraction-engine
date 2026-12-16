"""User Administration, Last-Admin Protection & Audit Log Services (ACIS V6 Subphase 6.1)."""

from __future__ import annotations

import os

from fastapi import HTTPException, status
from sqlalchemy import func, inspect as sa_inspect, select, text
from sqlalchemy.orm import Session

from app.core.auth import AuthenticatedReviewer, hash_password
from app.core.config import get_settings
from app.database.health import check_database_health
from app.models.governance import AuditLog, User
from app.schemas.admin import (
    AuditLogItem,
    AuditLogListResponse,
    SystemHealthResponse,
    UserCreateRequest,
    UserListResponse,
    UserOut,
    UserPasswordResetRequest,
    UserUpdateRequest,
)


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        user_id=int(user.user_id),
        username=str(user.username),
        email=user.email,
        role=str(user.role),  # type: ignore[arg-type]
        is_active=bool(user.is_active),
        created_at=user.created_at,
    )


def _count_other_active_admins(db: Session, *, exclude_user_id: int) -> int:
    return int(
        db.execute(
            select(func.count(User.user_id)).where(
                User.role == "admin",
                User.is_active.is_(True),
                User.user_id != int(exclude_user_id),
            )
        ).scalar_one()
    )


def list_users_service(
    db: Session,
    *,
    role: str | None = None,
    is_active: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> UserListResponse:
    stmt = select(User)
    cnt_stmt = select(func.count(User.user_id))
    if role is not None:
        stmt = stmt.where(User.role == role)
        cnt_stmt = cnt_stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
        cnt_stmt = cnt_stmt.where(User.is_active.is_(is_active))

    total = int(db.execute(cnt_stmt).scalar_one())
    rows = db.execute(stmt.order_by(User.user_id.asc()).limit(limit).offset(offset)).scalars().all()
    return UserListResponse(total_matching=total, limit=limit, offset=offset, items=[_to_user_out(u) for u in rows])


def get_user_service(db: Session, user_id: int) -> UserOut:
    user = db.get(User, int(user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return _to_user_out(user)


def create_user_service(db: Session, req: UserCreateRequest, actor: AuthenticatedReviewer) -> UserOut:
    existing = db.execute(select(User).where(User.username == req.username)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists")
    if req.email:
        email_dup = db.execute(select(User).where(User.email == req.email)).scalar_one_or_none()
        if email_dup is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        username=req.username.strip(),
        email=req.email.strip() if req.email else None,
        password_hash=hash_password(req.password, min_length=8),
        role=req.role,
        is_active=req.is_active,
    )
    db.add(user)
    db.flush()

    db.add(
        AuditLog(
            user_id=actor.user_id,
            action="USER_CREATED",
            entity_type="user",
            entity_id=str(user.user_id),
            metadata_json={"username": user.username, "role": user.role, "is_active": user.is_active},
        )
    )
    db.flush()
    return _to_user_out(user)


def update_user_service(db: Session, user_id: int, req: UserUpdateRequest, actor: AuthenticatedReviewer) -> UserOut:
    user = db.get(User, int(user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    new_role = req.role if req.role is not None else str(user.role)
    new_active = req.is_active if req.is_active is not None else bool(user.is_active)

    if str(user.role) == "admin" and bool(user.is_active) and (new_role != "admin" or not new_active):
        if _count_other_active_admins(db, exclude_user_id=user.user_id) == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote or deactivate the last active administrator",
            )

    if req.email is not None:
        cleaned_email = req.email.strip() or None
        if cleaned_email:
            email_dup = db.execute(
                select(User).where(User.email == cleaned_email, User.user_id != user.user_id)
            ).scalar_one_or_none()
            if email_dup is not None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
        user.email = cleaned_email

    prev_role, prev_active = str(user.role), bool(user.is_active)
    user.role = new_role
    user.is_active = new_active
    db.flush()

    db.add(
        AuditLog(
            user_id=actor.user_id,
            action="USER_UPDATED",
            entity_type="user",
            entity_id=str(user.user_id),
            metadata_json={
                "prev_role": prev_role,
                "new_role": new_role,
                "prev_active": prev_active,
                "new_active": new_active,
            },
        )
    )
    db.flush()
    return _to_user_out(user)


def deactivate_user_service(db: Session, user_id: int, actor: AuthenticatedReviewer) -> UserOut:
    return update_user_service(db, user_id, UserUpdateRequest(is_active=False), actor)


def reactivate_user_service(db: Session, user_id: int, actor: AuthenticatedReviewer) -> UserOut:
    return update_user_service(db, user_id, UserUpdateRequest(is_active=True), actor)


def reset_user_password_service(
    db: Session, user_id: int, req: UserPasswordResetRequest, actor: AuthenticatedReviewer
) -> UserOut:
    user = db.get(User, int(user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.password_hash = hash_password(req.new_password, min_length=8)
    db.flush()

    db.add(
        AuditLog(
            user_id=actor.user_id,
            action="USER_PASSWORD_RESET",
            entity_type="user",
            entity_id=str(user.user_id),
            metadata_json={"username": user.username, "reason": req.reason[:300]},
        )
    )
    db.flush()
    return _to_user_out(user)


def list_audit_logs_service(
    db: Session,
    *,
    action: str | None = None,
    entity_type: str | None = None,
    user_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditLogListResponse:
    stmt = select(AuditLog)
    cnt_stmt = select(func.count(AuditLog.audit_id))
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
        cnt_stmt = cnt_stmt.where(AuditLog.action == action)
    if entity_type is not None:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
        cnt_stmt = cnt_stmt.where(AuditLog.entity_type == entity_type)
    if user_id is not None:
        stmt = stmt.where(AuditLog.user_id == int(user_id))
        cnt_stmt = cnt_stmt.where(AuditLog.user_id == int(user_id))

    total = int(db.execute(cnt_stmt).scalar_one())
    rows = db.execute(stmt.order_by(AuditLog.audit_id.desc()).limit(limit).offset(offset)).scalars().all()
    items = [
        AuditLogItem(
            audit_id=int(r.audit_id),
            user_id=int(r.user_id) if r.user_id is not None else None,
            action=str(r.action),
            entity_type=str(r.entity_type),
            entity_id=str(r.entity_id),
            before_hash=r.before_hash,
            after_hash=r.after_hash,
            metadata_json=r.metadata_json,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return AuditLogListResponse(total_matching=total, limit=limit, offset=offset, items=items)


def get_system_health_service(db: Session) -> SystemHealthResponse:
    settings = get_settings()
    env = (os.environ.get("ENVIRONMENT") or settings.environment or "local_dev").strip()
    env_secret = os.environ.get("ACIS_AUTH_SECRET")
    if env_secret is None and settings.auth_secret is not None:
        env_secret = settings.auth_secret.get_secret_value()
    secret_configured = bool((env_secret or "").strip())

    db_status = check_database_health(db.get_bind())
    alembic_rev = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
    has_rev_table = bool(sa_inspect(db.get_bind()).has_table("token_revocations"))
    active_admins = int(
        db.execute(
            select(func.count(User.user_id)).where(User.role == "admin", User.is_active.is_(True))
        ).scalar_one()
    )
    return SystemHealthResponse(
        status="ok" if db_status.connected else "degraded",
        environment=env,
        auth_secret_configured=secret_configured,
        token_revocations_table_present=has_rev_table,
        alembic_revision=str(alembic_rev) if alembic_rev else None,
        database_connected=db_status.connected,
        database_name=db_status.database_name,
        postgis_version=db_status.postgis_version,
        active_admin_count=active_admins,
    )
