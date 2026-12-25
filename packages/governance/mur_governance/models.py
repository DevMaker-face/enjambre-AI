"""Persistencia de la política del MUR."""

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

POLICY_KEY = "main"


class PolicyRecord(Base):
    __tablename__ = "policies"

    key: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[str] = mapped_column(String(40), default="")