"""Sesión cifrada punto a punto entre dos MUR.

Cada dirección tiene su propia clave AEAD y su contador de secuencia.
El receptor exige secuencia estrictamente creciente: las repeticiones
(replay) y los mensajes reordenados se rechazan. Una sesión nueva genera
un ``cid`` nuevo y, por tanto, claves nuevas; las sesiones antiguas
dejan de ser válidas.
"""

import json
from dataclasses import dataclass

from mur_kernel.errors import SecurityError
from mur_kernel.ids import new_uuid
from mur_security.primitives import AeadBox, SessionKeyMaterial, b64d, b64e


@dataclass
class SecureSession:
    """Estado de una sesión establecida (frame layer sobre WebSocket)."""

    cid: str
    mur_id: str  # identificador local
    peer_mur_id: str
    _box_send: AeadBox
    _box_recv: AeadBox
    _seq_send: int = 0
    _last_seq_recv: int = -1

    @classmethod
    def from_key_material(
        cls,
        cid: str,
        mur_id: str,
        peer_mur_id: str,
        km: SessionKeyMaterial,
        initiator: bool,
    ) -> "SecureSession":
        if initiator:
            return cls(
                cid=cid,
                mur_id=mur_id,
                peer_mur_id=peer_mur_id,
                _box_send=AeadBox(km.key_i2r, km.nonce_prefix_i2r),
                _box_recv=AeadBox(km.key_r2i, km.nonce_prefix_r2i),
            )
        return cls(
            cid=cid,
            mur_id=mur_id,
            peer_mur_id=peer_mur_id,
            _box_send=AeadBox(km.key_r2i, km.nonce_prefix_r2i),
            _box_recv=AeadBox(km.key_i2r, km.nonce_prefix_i2r),
        )

    def new_cid(self) -> str:
        """Genera un identificador de conexión nuevo (sesiones nuevas => claves nuevas)."""
        return new_uuid()

    @property
    def seq_send(self) -> int:
        return self._seq_send

    @property
    def seq_recv_last(self) -> int:
        return self._last_seq_recv

    def seal(self, envelope: dict) -> dict:
        """Cifra un envelope y devuelve el frame de transporte.

        Cada intento de entrega (incluidos reintentos) sella con una
        secuencia nueva; la deduplicación por ``envelope.id`` recae en la
        capa de enrutado del transporte.
        """
        seq = self._seq_send
        plaintext = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
        blob = self._box_send.seal(seq, plaintext)
        self._seq_send += 1
        return {"t": "enc", "c": self.cid, "s": seq, "d": b64e(blob)}

    def open(self, frame: dict) -> dict:
        """Descifra y valida un frame; devuelve el envelope o lanza SecurityError."""
        if not isinstance(frame, dict) or frame.get("t") != "enc":
            raise SecurityError("frame no es de tipo 'enc'")
        if frame.get("c") != self.cid:
            raise SecurityError("cid de sesión no coincide")
        seq = frame.get("s")
        if not isinstance(seq, int) or seq <= self._last_seq_recv:
            raise SecurityError(
                f"replay o secuencia fuera de orden (seq={seq}, última={self._last_seq_recv})"
            )
        blob = b64d(frame.get("d", ""))
        plaintext = self._box_recv.open(seq, blob)
        self._last_seq_recv = seq
        try:
            envelope = json.loads(plaintext.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SecurityError("envelope no es JSON válido") from exc
        if not isinstance(envelope, dict):
            raise SecurityError("envelope no es un objeto JSON")
        return envelope