"""notificaciones_preferencias_usuario

Revision ID: 6ef9bcdb0478
Revises: deba5e8530a4
Create Date: 2026-12-25 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '6ef9bcdb0478'
down_revision: Union[str, None] = 'deba5e8530a4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- notifications ---
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("notification_id", sa.String(40), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_mur_id", sa.String(80), nullable=False, server_default=""),
        sa.Column("source_type", sa.String(32), nullable=False, server_default=""),
        sa.Column("source_id", sa.String(40), nullable=False, server_default=""),
        sa.Column("state", sa.String(16), nullable=False, server_default="NEW"),
        sa.Column("priority", sa.String(16), nullable=False, server_default="normal"),
        sa.Column("audible", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("data", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("read_at", sa.String(40), nullable=True),
        sa.Column("dismissed_at", sa.String(40), nullable=True),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_notifications_notification_id"),
        "notifications",
        ["notification_id"],
        unique=True,
    )
    op.create_index(op.f("ix_notifications_category"), "notifications", ["category"])
    op.create_index(op.f("ix_notifications_state"), "notifications", ["state"])
    op.create_index(op.f("ix_notifications_created_at"), "notifications", ["created_at"])

    # --- user_preferences ---
    op.create_table(
        "user_preferences",
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    op.drop_table("user_preferences")
    op.drop_table("notifications")