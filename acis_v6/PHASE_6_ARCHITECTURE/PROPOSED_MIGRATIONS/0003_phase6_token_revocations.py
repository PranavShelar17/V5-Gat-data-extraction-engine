"""0003_phase6_token_revocations

Revision ID: 0003_phase6_token_revocations
Revises: 0002_phase4_planar_topology
Create Date: 2026-12-16 13:05:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_phase6_token_revocations"
down_revision = "0002_phase4_planar_topology"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "token_revocations",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("revoked_by", sa.Integer(), sa.ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(length=120), nullable=False, server_default="User logout"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_token_revocations_expires_at", "token_revocations", ["expires_at"], unique=False)
    op.create_index("ix_token_revocations_user_id", "token_revocations", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_token_revocations_user_id", table_name="token_revocations")
    op.drop_index("ix_token_revocations_expires_at", table_name="token_revocations")
    op.drop_table("token_revocations")
