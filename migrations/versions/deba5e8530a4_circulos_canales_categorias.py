"""circulos_canales_categorias

Revision ID: deba5e8530a4
Revises: 3111309dffd5
Create Date: 2026-12-25 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'deba5e8530a4'
down_revision: Union[str, None] = '3111309dffd5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- circles ---
    op.create_table(
        "circles",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("circle_id", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("circle_type", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("privacy", sa.String(16), nullable=False, server_default="PRIVATE"),
        sa.Column("owner_mur_id", sa.String(80), nullable=False),
        sa.Column("is_temporary", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_circles_circle_id"), "circles", ["circle_id"], unique=True)
    op.create_index(op.f("ix_circles_owner_mur_id"), "circles", ["owner_mur_id"])
    op.create_index(op.f("ix_circles_circle_type"), "circles", ["circle_type"])
    op.create_index(op.f("ix_circles_privacy"), "circles", ["privacy"])

    # --- circle_memberships ---
    op.create_table(
        "circle_memberships",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("circle_id", sa.String(40), nullable=False),
        sa.Column("member_mur_id", sa.String(80), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="member"),
        sa.Column("state", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("joined_at", sa.String(40), nullable=False),
        sa.Column("left_at", sa.String(40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_circle_memberships_circle_id"), "circle_memberships", ["circle_id"]
    )
    op.create_index(
        op.f("ix_circle_memberships_member_mur_id"),
        "circle_memberships",
        ["member_mur_id"],
    )
    op.create_index(
        op.f("ix_circle_memberships_role"), "circle_memberships", ["role"]
    )
    op.create_index(
        op.f("ix_circle_memberships_state"), "circle_memberships", ["state"]
    )

    # --- channel_categories ---
    op.create_table(
        "channel_categories",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("category_id", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("category_type", sa.String(32), nullable=False, server_default="custom"),
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("max_members", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_channel_categories_category_id"),
        "channel_categories",
        ["category_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_channel_categories_category_type"),
        "channel_categories",
        ["category_type"],
    )


def downgrade() -> None:
    op.drop_table("channel_categories")
    op.drop_table("circle_memberships")
    op.drop_table("circles")