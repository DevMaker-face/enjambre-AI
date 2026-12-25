"""tablon_publicaciones_coincidencias

Revision ID: 7ee7043c51b1
Revises: 6ef9bcdb0478
Create Date: 2026-12-25 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '7ee7043c51b1'
down_revision: Union[str, None] = '6ef9bcdb0478'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- board_posts ---
    op.create_table(
        "board_posts",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("post_id", sa.String(40), nullable=False),
        sa.Column("author_mur_id", sa.String(80), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.String(4000), nullable=False, server_default=""),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("location", sa.String(200), nullable=False, server_default=""),
        sa.Column("price", sa.String(100), nullable=False, server_default=""),
        sa.Column("condition", sa.String(100), nullable=False, server_default=""),
        sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("permissions", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_board_posts_post_id"), "board_posts", ["post_id"], unique=True)
    op.create_index(op.f("ix_board_posts_author_mur_id"), "board_posts", ["author_mur_id"])
    op.create_index(op.f("ix_board_posts_category"), "board_posts", ["category"])
    op.create_index(op.f("ix_board_posts_is_active"), "board_posts", ["is_active"])

    # --- board_matches ---
    op.create_table(
        "board_matches",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("post_id", sa.String(40), nullable=False),
        sa.Column("matcher_mur_id", sa.String(80), nullable=False),
        sa.Column("matched_mur_id", sa.String(80), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("notified", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_board_matches_post_id"), "board_matches", ["post_id"])
    op.create_index(op.f("ix_board_matches_matcher_mur_id"), "board_matches", ["matcher_mur_id"])
    op.create_index(op.f("ix_board_matches_matched_mur_id"), "board_matches", ["matched_mur_id"])
    op.create_index(op.f("ix_board_matches_notified"), "board_matches", ["notified"])


def downgrade() -> None:
    op.drop_table("board_matches")
    op.drop_table("board_posts")