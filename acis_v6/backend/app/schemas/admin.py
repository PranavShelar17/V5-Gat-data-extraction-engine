"""Pydantic Schemas for ACIS V6 Subphase 6.1 User Administration, Audit Logs & System Health."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RoleLiteral = Literal["viewer", "operator", "gis_engineer", "qa_approver", "admin"]


class UserOut(BaseModel):
    user_id: int
    username: str
    email: str | None
    role: RoleLiteral
    is_active: bool
    created_at: datetime


class UserListResponse(BaseModel):
    total_matching: int
    limit: int
    offset: int
    items: list[UserOut]


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: str | None = Field(default=None, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: RoleLiteral = "viewer"
    is_active: bool = True


class UserUpdateRequest(BaseModel):
    email: str | None = Field(default=None, max_length=160)
    role: RoleLiteral | None = None
    is_active: bool | None = None


class UserPasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)
    reason: str = Field(min_length=5, max_length=300)


class LogoutResponse(BaseModel):
    revoked: bool
    jti: str


class AuditLogItem(BaseModel):
    audit_id: int
    user_id: int | None
    action: str
    entity_type: str
    entity_id: str
    before_hash: str | None
    after_hash: str | None
    metadata_json: dict | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    total_matching: int
    limit: int
    offset: int
    items: list[AuditLogItem]


class SystemHealthResponse(BaseModel):
    status: str
    environment: str
    auth_secret_configured: bool
    token_revocations_table_present: bool
    alembic_revision: str | None
    database_connected: bool
    database_name: str
    postgis_version: str | None
    active_admin_count: int
