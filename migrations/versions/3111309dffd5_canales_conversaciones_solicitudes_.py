"""canales_conversaciones_solicitudes_comunicacion

Revision ID: 3111309dffd5
Revises: 438c9232abf8
Create Date: 2026-12-25 11:44:17.888772

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '3111309dffd5'
down_revision: Union[str, None] = '438c9232abf8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- communication_channels ---
    op.create_table(
        "communication_channels",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("channel_id", sa.String(40), nullable=False),
        sa.Column("peer_mur_id", sa.String(80), nullable=False),
        sa.Column("state", sa.String(32), nullable=False, server_default="DISCOVERED"),
        sa.Column("endpoint", sa.String(255), nullable=False, server_default=""),
        sa.Column("peer_ed25519_pub", sa.String(64), nullable=False, server_default=""),
        sa.Column("peer_x25519_pub", sa.String(64), nullable=False, server_default=""),
        sa.Column("capabilities", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("last_used_at", sa.String(40), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_communication_channels_channel_id"),
        "communication_channels",
        ["channel_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_communication_channels_peer_mur_id"),
        "communication_channels",
        ["peer_mur_id"],
    )
    op.create_index(
        op.f("ix_communication_channels_state"),
        "communication_channels",
        ["state"],
    )

    # --- conversations ---
    op.create_table(
        "conversations",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("conversation_id", sa.String(40), nullable=False),
        sa.Column("channel_id", sa.String(40), nullable=False),
        sa.Column("peer_mur_id", sa.String(80), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="OPENING"),
        sa.Column("started_at", sa.String(40), nullable=False),
        sa.Column("ended_at", sa.String(40), nullable=True),
        sa.Column("initiator_mur_id", sa.String(80), nullable=False, server_default=""),
        sa.Column("close_reason", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_conversations_conversation_id"),
        "conversations",
        ["conversation_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_conversations_peer_mur_id"),
        "conversations",
        ["peer_mur_id"],
    )
    op.create_index(
        op.f("ix_conversations_state"),
        "conversations",
        ["state"],
    )

    # --- communication_requests ---
    op.create_table(
        "communication_requests",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("request_id", sa.String(40), nullable=False),
        sa.Column("peer_mur_id", sa.String(80), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="NEW"),
        sa.Column("channel_id", sa.String(40), nullable=False, server_default=""),
        sa.Column("conversation_id", sa.String(40), nullable=False, server_default=""),
        sa.Column("purpose", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.Column("responded_at", sa.String(40), nullable=True),
        sa.Column("response_reason", sa.Text(), nullable=False, server_default=""),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_communication_requests_request_id"),
        "communication_requests",
        ["request_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_communication_requests_peer_mur_id"),
        "communication_requests",
        ["peer_mur_id"],
    )
    op.create_index(
        op.f("ix_communication_requests_state"),
        "communication_requests",
        ["state"],
    )


def downgrade() -> None:
    op.drop_table("communication_requests")
    op.drop_table("conversations")
    op.drop_table("communication_channels")