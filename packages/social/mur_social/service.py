"""Servicio social: máquina de estados de relaciones e invitaciones firmadas.

Responsabilidades:
- Grafo social local (DESCUBIERTO -> INVITADO -> PENDIENTE -> CONECTADO,
  con BLOQUEADO teniéndose siempre que prevalece).
- Invitaciones firmadas con la identidad del emisor, revocables y caducables.
- Presentaciones sociales con verificación previa de políticas.

El envío real de mensajes lo orquesta mur_node (capa de transporte); este
servicio sólidamente gestiona estado y verificación criptográfica.
"""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from typing import Any

from mur_kernel.canonical import canonical_json
from mur_kernel.clock import iso, parse_iso, utcnow
from mur_kernel.db import UnitOfWork
from mur_kernel.errors import Conflict, GovernanceDenied, PeerBlocked, SecurityError
from mur_kernel.ids import new_uuid
from mur_kernel.protocols import EventSink, LocalIdentity
from mur_governance.service import ACTION_AUTO_ACCEPT_CONNECTION, GovernanceService
from mur_social.models import (
    ALLOWED_TRANSITIONS,
    INVITE_ACTIVE,
    INVITE_EXPIRED,
    INVITE_REVOKED,
    INVITE_USED,
    PRESENTATION_ACCEPTED,
    PRESENTATION_DECLINED,
    PRESENTATION_PENDING,
    PRESENTATION_SENT,
    RELATION_STATES,
    STATE_BLOCKED,
    STATE_CONNECTED,
    STATE_DISCOVERED,
    STATE_INVITED,
    STATE_PENDING,
    Invitation,
    Presentation,
    Relationship,
)
from mur_security.primitives import b64d, verify
from mur_security.primitives import ed25519_public_from_raw


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class SocialService:
    def __init__(
        self,
        uow: UnitOfWork,
        local: LocalIdentity,
        governance: GovernanceService | None = None,
        obs: EventSink | None = None,
    ) -> None:
        self._uow = uow
        self._local = local
        self._governance = governance
        self._obs = obs

    # ------------------------------------------------------------------ util
    def _now(self):
        return utcnow()

    def _emit(self, kind: str, **detail) -> None:
        if self._obs:
            self._obs.event(kind, **detail)

    def _transition(self, relationship: Relationship, new_state: str) -> None:
        allowed = ALLOWED_TRANSITIONS.get(relationship.state, set())
        if new_state not in allowed:
            raise Conflict(
                f"transición de relación inválida: {relationship.state} -> {new_state}"
            )
        relationship.state = new_state
        relationship.updated_at = iso(self._now())

    # ---------------------------------------------------------- descubrimiento
    def discover(self, profile: dict[str, Any]) -> Relationship:
        """Registra un MUR descubierto (mDNS, presentación o anuncio).

        El descubrimiento NO implica autorización automática para conectar.
        """
        peer_id = profile.get("mur_id", "")
        if not peer_id or peer_id == self._local.mur_id:
            raise Conflict("perfil de par inválido")
        with self._uow.session() as session:
            relationship = (
                session.query(Relationship)
                .filter(Relationship.peer_mur_id == peer_id)
                .one_or_none()
            )
            if relationship is None:
                relationship = Relationship(
                    id=new_uuid(),
                    peer_mur_id=peer_id,
                    state=STATE_DISCOVERED,
                    peer_profile=profile,
                    peer_ed25519_pub=profile.get("public_key", ""),
                    peer_x25519_pub=profile.get("public_key_x25519", ""),
                    capabilities=list(profile.get("capabilities", [])),
                    created_at=iso(self._now()),
                    updated_at=iso(self._now()),
                )
                session.add(relationship)
                self._emit("relationship.discovered", peer=peer_id)
            elif relationship.state != STATE_BLOCKED:
                # Actualiza el anuncio sin degradar el estado de la relación.
                relationship.peer_profile = profile
                relationship.peer_ed25519_pub = profile.get(
                    "public_key", relationship.peer_ed25519_pub
                )
                relationship.peer_x25519_pub = profile.get(
                    "public_key_x25519", relationship.peer_x25519_pub
                )
                relationship.capabilities = list(profile.get("capabilities", []))
                relationship.updated_at = iso(self._now())
            session.flush()
            session.expunge(relationship)
            return relationship

    def get(self, peer_mur_id: str) -> Relationship | None:
        with self._uow.session() as session:
            relationship = (
                session.query(Relationship)
                .filter(Relationship.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if relationship:
                session.expunge(relationship)
            return relationship

    def list(self, state: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            query = session.query(Relationship)
            if state:
                if state not in RELATION_STATES:
                    raise Conflict(f"estado desconocido: {state}")
                query = query.filter(Relationship.state == state)
            rows = query.order_by(Relationship.updated_at.desc()).limit(limit).all()
            return [self._rel_to_dict(row) for row in rows]

    @staticmethod
    def _rel_to_dict(row: Relationship) -> dict[str, Any]:
        return {
            "id": row.id,
            "peer_mur_id": row.peer_mur_id,
            "state": row.state,
            "profile": row.peer_profile or {},
            "peer_ed25519_pub": row.peer_ed25519_pub,
            "peer_x25519_pub": row.peer_x25519_pub,
            "capabilities": row.capabilities or [],
            "note": row.note,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }

    def capabilities(self, peer_mur_id: str) -> list[str]:
        relationship = self.get(peer_mur_id)
        return list(relationship.capabilities) if relationship else []

    def set_peer_endpoint(self, peer_mur_id: str, endpoint: str) -> None:
        """Guarda el endpoint conocido del par (mDNS, invitación o anuncio)."""
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            profile = dict(relationship.peer_profile or {})
            profile["endpoint"] = endpoint
            relationship.peer_profile = profile
            relationship.updated_at = iso(self._now())

    def peer_endpoint(self, peer_mur_id: str) -> str:
        relationship = self.get(peer_mur_id)
        if not relationship:
            return ""
        return str((relationship.peer_profile or {}).get("endpoint", ""))

    def update_peer_profile(
        self, peer_mur_id: str, profile: dict[str, Any], presented_ik_b64: str | None = None
    ) -> Relationship:
        """Actualiza el anuncio de un par; verifica coherencia de clave."""
        with self._uow.session() as session:
            relationship = (
                session.query(Relationship)
                .filter(Relationship.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if relationship is None:
                raise Conflict(f"par desconocido: {peer_mur_id}")
            if presented_ik_b64 and relationship.peer_ed25519_pub:
                if presented_ik_b64 != relationship.peer_ed25519_pub:
                    raise SecurityError(
                        f"la clave presentada por {peer_mur_id} no coincide con la registrada"
                    )
            relationship.peer_profile = profile
            relationship.capabilities = list(profile.get("capabilities", []))
            relationship.updated_at = iso(self._now())
            session.flush()
            session.expunge(relationship)
            return relationship

    # ----------------------------------------------------------- bloqueos
    def block(self, peer_mur_id: str) -> Relationship:
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            self._transition(relationship, STATE_BLOCKED)
            relationship.note = "bloqueado explícitamente por el usuario/MUR"
            session.flush()
            session.expunge(relationship)
        self._emit("relationship.blocked", peer=peer_mur_id)
        return relationship

    def unblock(self, peer_mur_id: str) -> Relationship:
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            if relationship.state != STATE_BLOCKED:
                raise Conflict("la relación no está bloqueada")
            self._transition(relationship, STATE_DISCOVERED)
            relationship.note = ""
            session.flush()
            session.expunge(relationship)
        self._emit("relationship.unblocked", peer=peer_mur_id)
        return relationship

    def remove(self, peer_mur_id: str) -> None:
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            session.delete(relationship)
        self._emit("relationship.removed", peer=peer_mur_id)

    def _require(self, session, peer_mur_id: str) -> Relationship:
        relationship = (
            session.query(Relationship)
            .filter(Relationship.peer_mur_id == peer_mur_id)
            .one_or_none()
        )
        if relationship is None:
            raise Conflict(f"relación inexistente con {peer_mur_id}")
        return relationship

    def assert_not_blocked(self, peer_mur_id: str) -> None:
        """Los bloqueos prevalecen sobre invitaciones, presentaciones y solicitudes."""
        relationship = self.get(peer_mur_id)
        if relationship and relationship.state == STATE_BLOCKED:
            raise PeerBlocked(f"{peer_mur_id} está bloqueado")

    # --------------------------------------------------------- invitaciones
    def create_invitation(
        self,
        endpoint: str,
        expires_in_hours: int = 24,
        max_uses: int = 1,
        target_mur_id: str = "",
    ) -> tuple[dict[str, Any], str]:
        """Crea una invitación firmada; devuelve (registro, código)."""
        invite_id = new_uuid()
        expires_at = iso(self._now() + timedelta(hours=expires_in_hours))
        payload = {
            "mur_id": self._local.mur_id,
            "public_key": self._local.ed25519_public_b64,
            "public_key_x25519": self._local.x25519_public_b64,
            "endpoint": endpoint,
            "invite_id": invite_id,
            "expires_at": expires_at,
            "protocol_version": "1.0",
        }
        signature = self._local.sign(canonical_json(payload))
        code = f"{_b64url_encode(canonical_json(payload))}.{_b64url_encode(signature)}"
        record = Invitation(
            id=new_uuid(),
            invite_id=invite_id,
            code=code,
            target_mur_id=target_mur_id,
            endpoint=endpoint,
            state=INVITE_ACTIVE,
            uses=0,
            max_uses=max(1, max_uses),
            created_at=iso(self._now()),
            expires_at=expires_at,
        )
        with self._uow.session() as session:
            session.add(record)
        if target_mur_id and target_mur_id != self._local.mur_id:
            self.discover(
                {
                    "mur_id": target_mur_id,
                    "public_key": "",
                    "capabilities": [],
                }
            )
            with self._uow.session() as session:
                relationship = self._require(session, target_mur_id)
                if relationship.state in (STATE_DISCOVERED, STATE_PENDING):
                    self._transition(relationship, STATE_INVITED)
        self._emit("invitation.created", peer=target_mur_id, invite_id=invite_id)
        return self._invite_to_dict(record), code

    @staticmethod
    def _invite_to_dict(record: Invitation) -> dict[str, Any]:
        return {
            "id": record.id,
            "invite_id": record.invite_id,
            "code": record.code,
            "target_mur_id": record.target_mur_id,
            "endpoint": record.endpoint,
            "state": record.state,
            "uses": record.uses,
            "max_uses": record.max_uses,
            "created_at": record.created_at,
            "expires_at": record.expires_at,
        }

    def list_invitations(self, include_expired: bool = False) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = session.query(Invitation).order_by(Invitation.created_at.desc()).all()
            result = []
            now = self._now()
            for row in rows:
                expired = parse_iso(row.expires_at) < now
                if expired and row.state == INVITE_ACTIVE:
                    row.state = INVITE_EXPIRED
                if expired and not include_expired:
                    continue
                result.append(self._invite_to_dict(row))
            session.flush()
            return result

    def revoke_invitation(self, invite_id: str) -> None:
        with self._uow.session() as session:
            record = (
                session.query(Invitation)
                .filter(Invitation.invite_id == invite_id)
                .one_or_none()
            )
            if record is None:
                raise Conflict(f"invitación {invite_id} inexistente")
            record.state = INVITE_REVOKED
            session.flush()
        self._emit("invitation.revoked", invite_id=invite_id)

    @staticmethod
    def parse_invitation(code: str) -> dict[str, Any]:
        """Verifica firma y estructura de un código de invitación (sin consumirla)."""
        try:
            payload_part, sig_part = code.split(".", 1)
            payload_dict = _loads_b64url(payload_part)
            if not isinstance(payload_dict, dict):
                raise SecurityError("payload de invitación inválido")
            payload = canonical_json(payload_dict)
            signature = _b64url_decode(sig_part)
        except SecurityError:
            raise
        except Exception as exc:  # noqa: BLE001 - código mal formado
            raise SecurityError(f"código de invitación inválido: {exc}") from exc
        public_key_b64 = payload_dict.get("public_key", "")
        try:
            public_key = ed25519_public_from_raw(b64d(public_key_b64))
        except Exception as exc:  # noqa: BLE001
            raise SecurityError("código de invitación: clave pública inválida") from exc
        if not verify(public_key, payload, signature):
            raise SecurityError("firma de invitación inválida")
        expires_at = payload_dict.get("expires_at", "")
        if expires_at:
            try:
                if parse_iso(expires_at) < utcnow():
                    raise SecurityError("invitación caducada")
            except ValueError as exc:
                raise SecurityError("invitación con fecha inválida") from exc
        return payload_dict

    def find_invitation(self, invite_id: str) -> Invitation | None:
        with self._uow.session() as session:
            record = (
                session.query(Invitation)
                .filter(Invitation.invite_id == invite_id)
                .one_or_none()
            )
            if record:
                session.expunge(record)
            return record

    # --------------------------------------------- solicitudes de conexión
    def handle_connection_request(
        self, peer_profile: dict[str, Any], presented_ik_b64: str, invite_id: str | None
    ) -> tuple[bool, Relationship]:
        """Lado A: evalúa una solicitud de conexión entrante.

        Devuelve (auto_aceptar, relación). La auto-aceptación solo ocurre
        con política explícita Y invitación válida; en otro caso la
        relación queda PENDIENTE de decisión del usuario.
        """
        peer_id = peer_profile.get("mur_id", "")
        if not peer_id:
            raise Conflict("solicitud de conexión sin identificador de par")
        if peer_id == self._local.mur_id:
            raise Conflict("un MUR no puede solicitar conexión consigo mismo")
        self.assert_not_blocked(peer_id)

        # Coherencia criptográfica con el registro existente.
        existing = self.get(peer_id)
        if existing and existing.peer_ed25519_pub:
            if existing.peer_ed25519_pub != presented_ik_b64:
                raise SecurityError(
                    f"clave pública presentada por {peer_id} no coincide con la registrada"
                )

        valid_invitation = False
        if invite_id:
            record = self.find_invitation(invite_id)
            if (
                record
                and record.state == INVITE_ACTIVE
                and parse_iso(record.expires_at) >= self._now()
                and record.uses < record.max_uses
                and (not record.target_mur_id or record.target_mur_id == peer_id)
            ):
                valid_invitation = True

        auto_accept = False
        if self._governance:
            decision = self._governance.check(
                ACTION_AUTO_ACCEPT_CONNECTION,
                {"valid_invitation": valid_invitation, "peer_blocked": False},
            )
            auto_accept = decision.allowed

        with self._uow.session() as session:
            relationship = (
                session.query(Relationship)
                .filter(Relationship.peer_mur_id == peer_id)
                .one_or_none()
            )
            if relationship is None:
                relationship = Relationship(
                    id=new_uuid(),
                    peer_mur_id=peer_id,
                    state=STATE_DISCOVERED,
                    created_at=iso(self._now()),
                    updated_at=iso(self._now()),
                )
                session.add(relationship)
            relationship.peer_profile = peer_profile
            relationship.peer_ed25519_pub = presented_ik_b64
            relationship.capabilities = list(peer_profile.get("capabilities", []))
            if auto_accept:
                self._transition(relationship, STATE_CONNECTED)
                if invite_id:
                    invite = (
                        session.query(Invitation)
                        .filter(Invitation.invite_id == invite_id)
                        .one_or_none()
                    )
                    if invite:
                        invite.uses += 1
                        if invite.uses >= invite.max_uses:
                            invite.state = INVITE_USED
            else:
                if relationship.state in (STATE_DISCOVERED, STATE_INVITED):
                    self._transition(relationship, STATE_PENDING)
            session.flush()
            session.expunge(relationship)
        self._emit(
            "connection.request_received",
            peer=peer_id,
            auto_accept=auto_accept,
            invite_id=invite_id or "",
        )
        return auto_accept, relationship

    def accept_connection(self, peer_mur_id: str) -> Relationship:
        """Confirma la conexión (tras intercambio de aceptaciones)."""
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            if relationship.state == STATE_BLOCKED:
                raise PeerBlocked(f"{peer_mur_id} está bloqueado")
            if relationship.state != STATE_CONNECTED:
                self._transition(relationship, STATE_CONNECTED)
            session.flush()
            session.expunge(relationship)
        self._emit("connection.connected", peer=peer_mur_id)
        return relationship

    def mark_connection_pending(self, peer_mur_id: str) -> Relationship:
        """Lado solicitante: queda a la espera de la decisión del par."""
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            if relationship.state in (STATE_DISCOVERED, STATE_INVITED):
                self._transition(relationship, STATE_PENDING)
            session.flush()
            session.expunge(relationship)
            return relationship

    def reject_connection(self, peer_mur_id: str, reason: str = "") -> Relationship:
        with self._uow.session() as session:
            relationship = self._require(session, peer_mur_id)
            if relationship.state != STATE_BLOCKED:
                self._transition(relationship, STATE_DISCOVERED)
                relationship.note = f"solicitud rechazada: {reason}"[:500]
            session.flush()
            session.expunge(relationship)
        self._emit("connection.rejected", peer=peer_mur_id, reason=reason)
        return relationship

    # ------------------------------------------------------- presentaciones
    def create_presentation(
        self, subject_profiles: list[dict[str, Any]], message: str = "", expires_in_hours: int = 24
    ) -> Presentation:
        """El MUR local presenta a dos contactos entre sí.

        Verifica políticas antes de facilitar el descubrimiento; la
        presentación no establece relación automática.
        """
        if len(subject_profiles) != 2:
            raise Conflict("una presentación involucra exactamente dos sujetos")
        if self._governance:
            decision = self._governance.check(
                "present_contacts", {"peer_blocked": False}
            )
            if not decision.allowed:
                raise GovernanceDenied(decision.reason)
        expires_at = iso(self._now() + timedelta(hours=expires_in_hours))
        record = Presentation(
            id=new_uuid(),
            role="PRESENTER",
            presenter_mur_id=self._local.mur_id,
            counterpart_mur_id="",
            counterpart_profile={},
            message=message,
            state=PRESENTATION_SENT,
            created_at=iso(self._now()),
            expires_at=expires_at,
        )
        # Sólo se registra la presentación como PRESENTER; cada sujeto
        # receptor creará su propio registro al recibir el mensaje
        # (receive_presentation), pues cada MUR tiene su DB local.
        with self._uow.session() as session:
            session.add(record)
        self._emit(
            "presentation.created",
            peers=[p.get("mur_id", "") for p in subject_profiles],
        )
        return record

    def receive_presentation(
        self, presenter_mur_id: str, counterpart_profile: dict[str, Any], message: str = ""
    ) -> Presentation:
        """Registra una presentación recibida y marca al sujeto como DESCUBIERTO."""
        self.assert_not_blocked(presenter_mur_id)
        counterpart_id = counterpart_profile.get("mur_id", "")
        record = Presentation(
            id=new_uuid(),
            role="RECIPIENT",
            presenter_mur_id=presenter_mur_id,
            counterpart_mur_id=counterpart_id,
            counterpart_profile=counterpart_profile,
            message=message,
            state=PRESENTATION_PENDING,
            created_at=iso(self._now()),
            expires_at="",
        )
        with self._uow.session() as session:
            session.add(record)
        if counterpart_id and counterpart_id != self._local.mur_id:
            self.discover(counterpart_profile)
        self._emit("presentation.received", peer=counterpart_id, presenter=presenter_mur_id)
        return record

    def respond_presentation(self, presentation_id: str, accept: bool) -> Presentation:
        with self._uow.session() as session:
            record = session.get(Presentation, presentation_id)
            if record is None:
                raise Conflict("presentación inexistente")
            if record.state not in (PRESENTATION_PENDING,):
                raise Conflict("la presentación ya fue respondida")
            record.state = PRESENTATION_ACCEPTED if accept else PRESENTATION_DECLINED
            session.flush()
            session.expunge(record)
        self._emit(
            "presentation.responded",
            peer=record.counterpart_mur_id,
            accepted=accept,
        )
        return record

    def list_presentations(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._uow.session() as session:
            rows = (
                session.query(Presentation)
                .order_by(Presentation.created_at.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "id": row.id,
                    "role": row.role,
                    "presenter_mur_id": row.presenter_mur_id,
                    "counterpart_mur_id": row.counterpart_mur_id,
                    "counterpart_profile": row.counterpart_profile or {},
                    "message": row.message,
                    "state": row.state,
                    "created_at": row.created_at,
                    "expires_at": row.expires_at,
                }
                for row in rows
            ]


def _loads_b64url(value: str) -> Any:
    return json.loads(_b64url_decode(value).decode("utf-8"))