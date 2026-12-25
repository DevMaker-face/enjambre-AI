"""Persistencia autorizada del historial de mensajería.

Sólo se persisten los mensajes directos (tipo MESSAGE) y metadatos
mnimos de entrega; las claves y secretos nunca se registran. La
persistencia es local y decidida por el nodo (local-first).
"""

from sqlalchemy import JSON, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from mur_kernel.db import Base

DIRECTION_IN = "in"
DIRECTION_OUT = "out"


class MessageRecord(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # envelope id
    conv_id: Mapped[str] = mapped_column(String(64), default="", index=True)
    peer_mur_id: Mapped[str] = mapped_column(String(80), index=True)
    direction: Mapped[str] = mapped_column(String(4), index=True)
    msg_type: Mapped[str] = mapped_column(String(32), default="MESSAGE")
    text: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[str] = mapped_column(String(40), index=True)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)