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
    ALLOWED_CONN_TRANSITIONS,
    ALLOWED_TRANSITIONS,
    CIRCLE_PRIVACIES,
    CIRCLE_PRIVACY_PRIVATE,
    CIRCLE_PRIVACY_PUBLIC,
    CIRCLE_PRIVACY_RESTRICTED,
    CIRCLE_PRIVACY_TEMPORARY,
    CIRCLE_ROLE_MEMBER,
    CIRCLE_ROLE_MODERATOR,
    CIRCLE_ROLE_OWNER,
    CIRCLE_ROLES,
    CIRCLE_TYPE_CUSTOM,
    CIRCLE_TYPES,
    COMM_REQ_ACTIVE,
    COMM_REQ_ACCEPTED,
    COMM_REQ_BLOCKED,
    COMM_REQ_DEFERRED,
    COMM_REQ_EXPIRED,
    COMM_REQ_NEW,
    COMM_REQ_PENDING,
    COMM_REQ_REJECTED,
    COMM_REQ_STATES,
    CONN_STATE_CHANNEL_ESTABLISHED,
    CONN_STATE_CHANNEL_OPERATIONAL,
    CONN_STATE_CONNECTION_INTERRUPTED,
    CONN_STATE_CONNECTION_REVOKED,
    CONN_STATE_DISCOVERED,
    CONN_STATE_IDENTIFIED,
    CONN_STATE_LINKED,
    CONN_STATE_REQUEST_SENT,
    CONN_STATE_VALIDATED_BILATERALLY,
    CONN_STATE_VALIDATION_PENDING,
    CONN_STATES,
    CONVO_STATE_CLOSED,
    CONVO_STATE_CLOSING,
    CONVO_STATE_OPEN,
    CONVO_STATE_OPENING,
    CONVO_STATES,
    INVITE_ACTIVE,
    INVITE_EXPIRED,
    INVITE_REVOKED,
    INVITE_USED,
    MEMBERSHIP_ACTIVE,
    MEMBERSHIP_PENDING,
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
    ChannelCategory,
    Circle,
    CircleMembership,
    CommunicationChannel,
    CommunicationRequest,
    Conversation,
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


    # --------------------------------------------- canales de comunicación
    def create_or_get_channel(
        self, peer_mur_id: str, endpoint: str = "", presented_ik_b64: str = ""
    ) -> dict[str, Any]:
        """Crea o devuelve el canal de comunicación existente con un par.

        Si ya existe un canal, lo devuelve sin crear duplicados.
        """
        with self._uow.session() as session:
            channel = (
                session.query(CommunicationChannel)
                .filter(CommunicationChannel.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if channel is None:
                channel = CommunicationChannel(
                    id=new_uuid(),
                    channel_id=new_uuid(),
                    peer_mur_id=peer_mur_id,
                    state=CONN_STATE_DISCOVERED,
                    endpoint=endpoint,
                    peer_ed25519_pub=presented_ik_b64,
                    created_at=iso(self._now()),
                    updated_at=iso(self._now()),
                )
                session.add(channel)
                session.flush()
                session.expunge(channel)
                self._emit(
                    "channel.created", peer=peer_mur_id, channel_id=channel.channel_id
                )
            else:
                session.expunge(channel)
            return self._channel_to_dict(channel)

    def get_channel(self, peer_mur_id: str) -> dict[str, Any] | None:
        """Devuelve el canal de comunicación con un par, o None si no existe."""
        with self._uow.session() as session:
            channel = (
                session.query(CommunicationChannel)
                .filter(CommunicationChannel.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if channel:
                session.expunge(channel)
                return self._channel_to_dict(channel)
            return None

    def list_channels(self, state: str | None = None) -> list[dict[str, Any]]:
        """Lista canales de comunicación, opcionalmente filtrados por estado."""
        with self._uow.session() as session:
            query = session.query(CommunicationChannel)
            if state:
                if state not in CONN_STATES:
                    raise Conflict(f"estado de conexión desconocido: {state}")
                query = query.filter(CommunicationChannel.state == state)
            rows = query.order_by(CommunicationChannel.updated_at.desc()).all()
            return [self._channel_to_dict(row) for row in rows]

    def update_channel_state(
        self,
        peer_mur_id: str,
        new_state: str,
        endpoint: str | None = None,
        presented_ik_b64: str | None = None,
    ) -> dict[str, Any]:
        """Actualiza el estado de un canal siguiendo las transiciones permitidas."""
        with self._uow.session() as session:
            channel = (
                session.query(CommunicationChannel)
                .filter(CommunicationChannel.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if channel is None:
                raise Conflict(f"canal inexistente con {peer_mur_id}")
            allowed = ALLOWED_CONN_TRANSITIONS.get(channel.state, set())
            if new_state not in allowed:
                raise Conflict(
                    f"transición de conexión inválida: {channel.state} -> {new_state}"
                )
            channel.state = new_state
            channel.updated_at = iso(self._now())
            if endpoint:
                channel.endpoint = endpoint
            if presented_ik_b64:
                channel.peer_ed25519_pub = presented_ik_b64
            session.flush()
            session.expunge(channel)
            self._emit(
                "channel.state_changed",
                peer=peer_mur_id,
                channel_id=channel.channel_id,
                state=new_state,
            )
            return self._channel_to_dict(channel)

    def mark_channel_used(self, channel_id: str) -> None:
        """Marca la última vez que se usó un canal."""
        with self._uow.session() as session:
            channel = session.get(CommunicationChannel, channel_id)
            if channel:
                channel.last_used_at = iso(self._now())
                session.flush()

    # --------------------------------------------- solicitudes de comunicación
    def create_communication_request(
        self,
        peer_mur_id: str,
        purpose: str = "",
        expires_in_hours: int | None = 24,
    ) -> dict[str, Any]:
        """Crea una solicitud de comunicación hacia un par.

        Devuelve el registro de la solicitud. El estado inicial es NEW.
        """
        if peer_mur_id == self._local.mur_id:
            raise Conflict("un MUR no puede solicitar comunicación consigo mismo")
        self.assert_not_blocked(peer_mur_id)

        request_id = new_uuid()
        expires_at = None
        if expires_in_hours is not None:
            from datetime import timedelta

            expires_at = iso(self._now() + timedelta(hours=expires_in_hours))

        with self._uow.session() as session:
            existing = (
                session.query(CommunicationRequest)
                .filter(
                    CommunicationRequest.peer_mur_id == peer_mur_id,
                    CommunicationRequest.state.in_(
                        (COMM_REQ_NEW, COMM_REQ_PENDING, COMM_REQ_ACTIVE)
                    ),
                )
                .one_or_none()
            )
            if existing:
                raise Conflict(
                    f"ya existe una solicitud activa con {peer_mur_id} "
                    f"(estado {existing.state})"
                )
            record = CommunicationRequest(
                id=new_uuid(),
                request_id=request_id,
                peer_mur_id=peer_mur_id,
                state=COMM_REQ_PENDING,
                purpose=purpose,
                created_at=iso(self._now()),
                updated_at=iso(self._now()),
                expires_at=expires_at,
            )
            session.add(record)
            session.flush()
            session.expunge(record)
            result = self._comm_req_to_dict(record)

        self._emit(
            "communication_request.created",
            peer=peer_mur_id,
            request_id=request_id,
            purpose=purpose,
        )
        return result

    def get_communication_request(
        self, request_id: str
    ) -> dict[str, Any] | None:
        """Devuelve una solicitud de comunicación por su request_id."""
        with self._uow.session() as session:
            record = (
                session.query(CommunicationRequest)
                .filter(CommunicationRequest.request_id == request_id)
                .one_or_none()
            )
            if record:
                session.expunge(record)
                return self._comm_req_to_dict(record)
            return None

    def list_communication_requests(
        self, state: str | None = None
    ) -> list[dict[str, Any]]:
        """Lista solicitudes de comunicación, opcionalmente filtradas por estado."""
        with self._uow.session() as session:
            query = session.query(CommunicationRequest)
            if state:
                if state not in COMM_REQ_STATES:
                    raise Conflict(f"estado de solicitud desconocido: {state}")
                query = query.filter(CommunicationRequest.state == state)
            rows = query.order_by(CommunicationRequest.created_at.desc()).all()
            return [self._comm_req_to_dict(row) for row in rows]

    def expire_communication_requests(self) -> int:
        """Marca como EXPIRED las solicitudes cuya fecha límite venció."""
        now = self._now()
        expired = 0
        with self._uow.session() as session:
            rows = (
                session.query(CommunicationRequest)
                .filter(
                    CommunicationRequest.state.in_(
                        (COMM_REQ_NEW, COMM_REQ_PENDING)
                    ),
                    CommunicationRequest.expires_at.isnot(None),
                )
                .all()
            )
            for row in rows:
                try:
                    if parse_iso(row.expires_at or "") < now:
                        row.state = COMM_REQ_EXPIRED
                        row.responded_at = iso(now)
                        row.response_reason = "expirada"
                        expired += 1
                except ValueError:
                    pass
            session.flush()
        return expired

    def respond_communication_request(
        self, request_id: str, decision: str, reason: str = ""
    ) -> dict[str, Any]:
        """Responde a una solicitud de comunicación.

        decision: ACCEPTED | REJECTED | DEFERRED
        """
        if decision not in (COMM_REQ_ACCEPTED, COMM_REQ_REJECTED, COMM_REQ_DEFERRED):
            raise Conflict(f"decisión inválida: {decision}")

        with self._uow.session() as session:
            record = (
                session.query(CommunicationRequest)
                .filter(CommunicationRequest.request_id == request_id)
                .one_or_none()
            )
            if record is None:
                raise Conflict(f"solicitud {request_id} inexistente")
            if record.state != COMM_REQ_PENDING:
                raise Conflict(
                    f"la solicitud ya fue respondida (estado {record.state})"
                )
            record.state = decision
            record.responded_at = iso(self._now())
            record.response_reason = reason[:500]
            session.flush()
            session.expunge(record)
            result = self._comm_req_to_dict(record)

        self._emit(
            "communication_request.responded",
            peer=record.peer_mur_id,
            request_id=request_id,
            decision=decision,
            reason=reason,
        )
        return result

    # --------------------------------------------- conversaciones
    def open_conversation(
        self, peer_mur_id: str, channel_id: str | None = None
    ) -> dict[str, Any]:
        """Abre una conversación bilateralmente sobre un canal existente.

        Crea la conversación en estado OPENING; el par debe confirmar
        para pasarla a OPEN.
        """
        if peer_mur_id == self._local.mur_id:
            raise Conflict("un MUR no puede conversar consigo mismo")
        self.assert_not_blocked(peer_mur_id)

        with self._uow.session() as session:
            # Verificar que existe un canal operativo o establecido
            channel = None
            if channel_id:
                channel = session.get(CommunicationChannel, channel_id)
                if channel and channel.peer_mur_id != peer_mur_id:
                    raise Conflict("el canal no pertenece al par indicado")
            if channel is None:
                channel = (
                    session.query(CommunicationChannel)
                    .filter(
                        CommunicationChannel.peer_mur_id == peer_mur_id,
                        CommunicationChannel.state.in_(
                            (
                                CONN_STATE_CHANNEL_ESTABLISHED,
                                CONN_STATE_CHANNEL_OPERATIONAL,
                            )
                        ),
                    )
                    .one_or_none()
                )
            if channel is None:
                raise Conflict(
                    f"no hay canal operativo con {peer_mur_id} para abrir conversación"
                )

            # Verificar que no haya una conversación abierta ya
            existing = (
                session.query(Conversation)
                .filter(
                    Conversation.peer_mur_id == peer_mur_id,
                    Conversation.state.in_(
                        (CONVO_STATE_OPENING, CONVO_STATE_OPEN)
                    ),
                )
                .one_or_none()
            )
            if existing:
                raise Conflict(
                    f"ya existe una conversación abierta con {peer_mur_id}"
                )

            conversation = Conversation(
                id=new_uuid(),
                conversation_id=new_uuid(),
                channel_id=channel.channel_id,
                peer_mur_id=peer_mur_id,
                state=CONVO_STATE_OPENING,
                started_at=iso(self._now()),
                initiator_mur_id=self._local.mur_id,
            )
            session.add(conversation)
            session.flush()
            session.expunge(conversation)
            result = self._conversation_to_dict(conversation)

        # Actualizar estado del canal a operativo si no lo estaba
        if channel.state != CONN_STATE_CHANNEL_OPERATIONAL:
            self.update_channel_state(
                peer_mur_id, CONN_STATE_CHANNEL_OPERATIONAL
            )

        self._emit(
            "conversation.opening",
            peer=peer_mur_id,
            conversation_id=result["conversation_id"],
            channel_id=channel.channel_id,
        )
        return result

    def confirm_conversation_open(
        self, conversation_id: str, peer_mur_id: str
    ) -> dict[str, Any]:
        """El destinatario confirma la apertura de una conversación (OPENING -> OPEN)."""
        with self._uow.session() as session:
            conversation = (
                session.query(Conversation)
                .filter(Conversation.conversation_id == conversation_id)
                .one_or_none()
            )
            if conversation is None:
                raise Conflict(f"conversación {conversation_id} inexistente")
            if conversation.peer_mur_id != peer_mur_id:
                raise Conflict("la conversación no pertenece al par indicado")
            if conversation.state != CONVO_STATE_OPENING:
                raise Conflict(
                    f"la conversación no está en estado OPENING (actual: {conversation.state})"
                )
            conversation.state = CONVO_STATE_OPEN
            session.flush()
            session.expunge(conversation)
            result = self._conversation_to_dict(conversation)

        self._emit(
            "conversation.opened",
            peer=peer_mur_id,
            conversation_id=conversation_id,
        )
        return result

    def close_conversation(
        self, conversation_id: str, peer_mur_id: str, reason: str = ""
    ) -> dict[str, Any]:
        """Cierra una conversación bilateralmente (OPEN -> CLOSING -> CLOSED).

        El canal y la relación permanecen disponibles.
        """
        with self._uow.session() as session:
            conversation = (
                session.query(Conversation)
                .filter(Conversation.conversation_id == conversation_id)
                .one_or_none()
            )
            if conversation is None:
                raise Conflict(f"conversación {conversation_id} inexistente")
            if conversation.peer_mur_id != peer_mur_id:
                raise Conflict("la conversación no pertenece al par indicado")
            if conversation.state not in (CONVO_STATE_OPEN,):
                raise Conflict(
                    f"la conversación no está abierta (actual: {conversation.state})"
                )
            conversation.state = CONVO_STATE_CLOSING
            conversation.close_reason = reason[:500]
            session.flush()

            # Marcar como CLOSED (cierre bilateral asumido al confirmar)
            conversation.state = CONVO_STATE_CLOSED
            conversation.ended_at = iso(self._now())
            session.flush()
            session.expunge(conversation)
            result = self._conversation_to_dict(conversation)

        self._emit(
            "conversation.closed",
            peer=peer_mur_id,
            conversation_id=conversation_id,
            reason=reason,
        )
        return result

    def get_conversation(
        self, conversation_id: str
    ) -> dict[str, Any] | None:
        """Devuelve una conversación por su ID."""
        with self._uow.session() as session:
            conv = (
                session.query(Conversation)
                .filter(Conversation.conversation_id == conversation_id)
                .one_or_none()
            )
            if conv:
                session.expunge(conv)
                return self._conversation_to_dict(conv)
            return None

    def list_conversations(
        self, state: str | None = None, peer_mur_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Lista conversaciones, opcionalmente filtradas por estado y/o par."""
        with self._uow.session() as session:
            query = session.query(Conversation)
            if state:
                if state not in CONVO_STATES:
                    raise Conflict(f"estado de conversación desconocido: {state}")
                query = query.filter(Conversation.state == state)
            if peer_mur_id:
                query = query.filter(Conversation.peer_mur_id == peer_mur_id)
            rows = query.order_by(Conversation.started_at.desc()).all()
            return [self._conversation_to_dict(row) for row in rows]

    # --------------------------------------------- validación bilateral completa
    def establish_connection_bilaterally(
        self,
        peer_mur_id: str,
        peer_profile: dict[str, Any],
        presented_ik_b64: str,
        endpoint: str = "",
        auto_accept: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta el flujo completo de validación bilateral de conexión.

        Pasos:
        1. Verificar que no está bloqueado
        2. Verificar coherencia de claves
        3. Crear/actualizar Relationship (estado social)
        4. Crear o obtener CommunicationChannel
        5. Avanzar estados de conexión: DISCOVERED -> IDENTIFIED -> REQUEST_SENT
           -> VALIDATION_PENDING -> VALIDATED_BILATERALLY -> LINKED ->
           CHANNEL_ESTABLISHED -> CHANNEL_OPERATIONAL
        6. Devolver estado completo

        Si auto_accept es False, la conexión se deja en VALIDATION_PENDING
        para decisión del usuario.
        """
        if peer_mur_id == self._local.mur_id:
            raise Conflict("un MUR no puede conectar consigo mismo")
        self.assert_not_blocked(peer_mur_id)

        # 1. Coherencia criptográfica
        existing_rel = self.get(peer_mur_id)
        if existing_rel and existing_rel.peer_ed25519_pub:
            if existing_rel.peer_ed25519_pub != presented_ik_b64:
                raise SecurityError(
                    f"clave pública presentada por {peer_mur_id} no coincide con la registrada"
                )

        # 2. Actualizar/crear relación social
        with self._uow.session() as session:
            relationship = (
                session.query(Relationship)
                .filter(Relationship.peer_mur_id == peer_mur_id)
                .one_or_none()
            )
            if relationship is None:
                relationship = Relationship(
                    id=new_uuid(),
                    peer_mur_id=peer_mur_id,
                    state=STATE_DISCOVERED,
                    peer_profile=peer_profile,
                    peer_ed25519_pub=presented_ik_b64,
                    peer_x25519_pub=peer_profile.get("public_key_x25519", ""),
                    capabilities=list(peer_profile.get("capabilities", [])),
                    created_at=iso(self._now()),
                    updated_at=iso(self._now()),
                )
                session.add(relationship)
            else:
                relationship.peer_profile = peer_profile
                relationship.peer_ed25519_pub = presented_ik_b64
                relationship.capabilities = list(peer_profile.get("capabilities", []))
            # Avanzar relación a CONNECTED si no está bloqueada
            if relationship.state != STATE_BLOCKED:
                if relationship.state in (STATE_DISCOVERED, STATE_INVITED, STATE_PENDING):
                    self._transition(relationship, STATE_CONNECTED)
            session.flush()
            session.expunge(relationship)

        # 3. Crear o obtener canal de comunicación
        channel = self.create_or_get_channel(
            peer_mur_id, endpoint=endpoint, presented_ik_b64=presented_ik_b64
        )

        # 4. Avanzar estados de conexión
        conn = self.get_channel(peer_mur_id)
        states_sequence = [
            CONN_STATE_IDENTIFIED,
            CONN_STATE_REQUEST_SENT,
            CONN_STATE_VALIDATION_PENDING,
        ]
        for target_state in states_sequence:
            try:
                conn = self.update_channel_state(
                    peer_mur_id, target_state, endpoint=endpoint,
                    presented_ik_b64=presented_ik_b64,
                )
            except Conflict:
                # Ya estamos en ese estado o más adelante
                pass

        # 5. Si auto_accept, completar validación bilateral
        if auto_accept:
            for target_state in [
                CONN_STATE_VALIDATED_BILATERALLY,
                CONN_STATE_LINKED,
                CONN_STATE_CHANNEL_ESTABLISHED,
                CONN_STATE_CHANNEL_OPERATIONAL,
            ]:
                try:
                    conn = self.update_channel_state(
                        peer_mur_id, target_state
                    )
                except Conflict:
                    pass
        else:
            # Dejar en VALIDATION_PENDING para decisión del usuario
            try:
                self.update_channel_state(peer_mur_id, CONN_STATE_VALIDATION_PENDING)
            except Conflict:
                pass

        final_channel = self.get_channel(peer_mur_id)
        final_rel = self.get(peer_mur_id)

        self._emit(
            "connection.established_bilaterally",
            peer=peer_mur_id,
            channel_id=final_channel["channel_id"] if final_channel else None,
            auto_accept=auto_accept,
        )

        return {
            "peer_mur_id": peer_mur_id,
            "relationship": final_rel,
            "channel": final_channel,
            "auto_accept": auto_accept,
        }

    # --------------------------------------------- serializadores
    @staticmethod
    def _channel_to_dict(channel: CommunicationChannel) -> dict[str, Any]:
        return {
            "id": channel.id,
            "channel_id": channel.channel_id,
            "peer_mur_id": channel.peer_mur_id,
            "state": channel.state,
            "endpoint": channel.endpoint,
            "peer_ed25519_pub": channel.peer_ed25519_pub,
            "peer_x25519_pub": channel.peer_x25519_pub,
            "capabilities": channel.capabilities or [],
            "created_at": channel.created_at,
            "updated_at": channel.updated_at,
            "last_used_at": channel.last_used_at,
            "note": channel.note,
        }

    @staticmethod
    def _comm_req_to_dict(record: CommunicationRequest) -> dict[str, Any]:
        return {
            "id": record.id,
            "request_id": record.request_id,
            "peer_mur_id": record.peer_mur_id,
            "state": record.state,
            "channel_id": record.channel_id,
            "conversation_id": record.conversation_id,
            "purpose": record.purpose,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "expires_at": record.expires_at,
            "responded_at": record.responded_at,
            "response_reason": record.response_reason,
        }

    @staticmethod
    def _conversation_to_dict(conv: Conversation) -> dict[str, Any]:
        return {
            "id": conv.id,
            "conversation_id": conv.conversation_id,
            "channel_id": conv.channel_id,
            "peer_mur_id": conv.peer_mur_id,
            "state": conv.state,
            "started_at": conv.started_at,
            "ended_at": conv.ended_at,
            "initiator_mur_id": conv.initiator_mur_id,
            "close_reason": conv.close_reason,
        }

    # --------------------------------------------- círculos sociales
    def create_circle(
        self,
        name: str,
        circle_type: str = CIRCLE_TYPE_CUSTOM,
        privacy: str = CIRCLE_PRIVACY_PRIVATE,
        description: str = "",
        is_temporary: bool = False,
        expires_in_hours: int | None = None,
    ) -> dict[str, Any]:
        """Crea un círculo social propio."""
        if circle_type not in CIRCLE_TYPES:
            raise Conflict(f"tipo de círculo desconocido: {circle_type}")
        if privacy not in CIRCLE_PRIVACIES:
            raise Conflict(f"nivel de privacidad desconocido: {privacy}")

        expires_at = None
        if expires_in_hours is not None:
            from datetime import timedelta

            expires_at = iso(self._now() + timedelta(hours=expires_in_hours))

        circle_id = new_uuid()
        with self._uow.session() as session:
            circle = Circle(
                id=new_uuid(),
                circle_id=circle_id,
                name=name[:200],
                description=description,
                circle_type=circle_type,
                privacy=privacy,
                owner_mur_id=self._local.mur_id,
                is_temporary=is_temporary,
                expires_at=expires_at,
                created_at=iso(self._now()),
                updated_at=iso(self._now()),
            )
            session.add(circle)
            # El creador es el owner
            membership = CircleMembership(
                id=new_uuid(),
                circle_id=circle_id,
                member_mur_id=self._local.mur_id,
                role=CIRCLE_ROLE_OWNER,
                state=MEMBERSHIP_ACTIVE,
                joined_at=iso(self._now()),
            )
            session.add(membership)
            session.flush()
            session.expunge(circle)
            result = self._circle_to_dict(circle)

        self._emit(
            "circle.created",
            circle_id=circle_id,
            circle_type=circle_type,
            privacy=privacy,
        )
        return result

    def list_circles(self) -> list[dict[str, Any]]:
        """Lista los círculos a los que pertenece el MUR local."""
        with self._uow.session() as session:
            # Obtener IDs de círculos donde el MUR es miembro activo
            memberships = (
                session.query(CircleMembership)
                .filter(
                    CircleMembership.member_mur_id == self._local.mur_id,
                    CircleMembership.state == MEMBERSHIP_ACTIVE,
                )
                .all()
            )
            circle_ids = [m.circle_id for m in memberships]
            if not circle_ids:
                return []
            circles = (
                session.query(Circle)
                .filter(Circle.circle_id.in_(circle_ids))
                .order_by(Circle.created_at.desc())
                .all()
            )
            return [self._circle_to_dict(c) for c in circles]

    def get_circle(self, circle_id: str) -> dict[str, Any] | None:
        """Obtiene un círculo por su circle_id."""
        with self._uow.session() as session:
            circle = (
                session.query(Circle)
                .filter(Circle.circle_id == circle_id)
                .one_or_none()
            )
            if circle:
                session.expunge(circle)
                return self._circle_to_dict(circle)
            return None

    def add_member_to_circle(
        self, circle_id: str, member_mur_id: str, role: str = CIRCLE_ROLE_MEMBER
    ) -> dict[str, Any]:
        """Añade un miembro a un círculo (solo el owner o moderador)."""
        if role not in CIRCLE_ROLES:
            raise Conflict(f"rol de círculo desconocido: {role}")

        with self._uow.session() as session:
            circle = (
                session.query(Circle)
                .filter(Circle.circle_id == circle_id)
                .one_or_none()
            )
            if circle is None:
                raise Conflict(f"círculo {circle_id} inexistente")
            if circle.owner_mur_id != self._local.mur_id:
                # Verificar si es moderador
                membership = (
                    session.query(CircleMembership)
                    .filter(
                        CircleMembership.circle_id == circle_id,
                        CircleMembership.member_mur_id == self._local.mur_id,
                        CircleMembership.state == MEMBERSHIP_ACTIVE,
                        CircleMembership.role.in_((CIRCLE_ROLE_OWNER, CIRCLE_ROLE_MODERATOR)),
                    )
                    .one_or_none()
                )
                if membership is None:
                    raise Conflict("solo el owner o moderador puede añadir miembros")

            # Verificar que el miembro no ya exista
            existing = (
                session.query(CircleMembership)
                .filter(
                    CircleMembership.circle_id == circle_id,
                    CircleMembership.member_mur_id == member_mur_id,
                )
                .one_or_none()
            )
            if existing:
                raise Conflict(f"{member_mur_id} ya es miembro del círculo")

            membership = CircleMembership(
                id=new_uuid(),
                circle_id=circle_id,
                member_mur_id=member_mur_id,
                role=role,
                state=MEMBERSHIP_PENDING,
                joined_at=iso(self._now()),
            )
            session.add(membership)
            session.flush()
            session.expunge(membership)
            result = {
                "id": membership.id,
                "circle_id": membership.circle_id,
                "member_mur_id": membership.member_mur_id,
                "role": membership.role,
                "state": membership.state,
                "joined_at": membership.joined_at,
            }

        self._emit(
            "circle.member_added",
            circle_id=circle_id,
            member_mur_id=member_mur_id,
            role=role,
        )
        return result

    def accept_circle_invitation(
        self, circle_id: str, member_mur_id: str
    ) -> dict[str, Any]:
        """Acepta una invitación a un círculo (pendiente → activo)."""
        with self._uow.session() as session:
            membership = (
                session.query(CircleMembership)
                .filter(
                    CircleMembership.circle_id == circle_id,
                    CircleMembership.member_mur_id == member_mur_id,
                    CircleMembership.state == MEMBERSHIP_PENDING,
                )
                .one_or_none()
            )
            if membership is None:
                raise Conflict(
                    f"no hay invitación pendiente para {member_mur_id} en círculo {circle_id}"
                )
            membership.state = MEMBERSHIP_ACTIVE
            session.flush()
            session.expunge(membership)
            result = {
                "id": membership.id,
                "circle_id": membership.circle_id,
                "member_mur_id": membership.member_mur_id,
                "role": membership.role,
                "state": membership.state,
            }

        self._emit(
            "circle.member_activated",
            circle_id=circle_id,
            member_mur_id=member_mur_id,
        )
        return result

    def list_circle_members(self, circle_id: str) -> list[dict[str, Any]]:
        """Lista los miembros activos de un círculo."""
        with self._uow.session() as session:
            memberships = (
                session.query(CircleMembership)
                .filter(
                    CircleMembership.circle_id == circle_id,
                    CircleMembership.state == MEMBERSHIP_ACTIVE,
                )
                .all()
            )
            return [
                {
                    "id": m.id,
                    "circle_id": m.circle_id,
                    "member_mur_id": m.member_mur_id,
                    "role": m.role,
                    "state": m.state,
                    "joined_at": m.joined_at,
                }
                for m in memberships
            ]

    # --------------------------------------------- categorías de canal
    def create_channel_category(
        self,
        name: str,
        category_type: str = CIRCLE_TYPE_CUSTOM,
        description: str = "",
        is_public: bool = False,
        requires_approval: bool = False,
        max_members: int | None = None,
    ) -> dict[str, Any]:
        """Crea una categoría de canal especializada."""
        if category_type not in CIRCLE_TYPES:
            raise Conflict(f"tipo de categoría desconocido: {category_type}")

        category_id = new_uuid()
        with self._uow.session() as session:
            category = ChannelCategory(
                id=new_uuid(),
                category_id=category_id,
                name=name[:200],
                description=description,
                category_type=category_type,
                is_public=is_public,
                requires_approval=requires_approval,
                max_members=max_members,
                created_at=iso(self._now()),
                updated_at=iso(self._now()),
            )
            session.add(category)
            session.flush()
            session.expunge(category)
            result = self._category_to_dict(category)

        self._emit(
            "channel_category.created",
            category_id=category_id,
            category_type=category_type,
        )
        return result

    def list_channel_categories(self) -> list[dict[str, Any]]:
        """Lista las categorías de canal disponibles."""
        with self._uow.session() as session:
            rows = session.query(ChannelCategory).order_by(
                ChannelCategory.created_at.desc()
            ).all()
            return [self._category_to_dict(c) for c in rows]

    # --------------------------------------------- serializadores adicionales
    @staticmethod
    def _circle_to_dict(circle: Circle) -> dict[str, Any]:
        return {
            "id": circle.id,
            "circle_id": circle.circle_id,
            "name": circle.name,
            "description": circle.description,
            "circle_type": circle.circle_type,
            "privacy": circle.privacy,
            "owner_mur_id": circle.owner_mur_id,
            "is_temporary": circle.is_temporary,
            "expires_at": circle.expires_at,
            "created_at": circle.created_at,
            "updated_at": circle.updated_at,
        }

    @staticmethod
    def _category_to_dict(category: ChannelCategory) -> dict[str, Any]:
        return {
            "id": category.id,
            "category_id": category.category_id,
            "name": category.name,
            "description": category.description,
            "category_type": category.category_type,
            "is_public": category.is_public,
            "requires_approval": category.requires_approval,
            "max_members": category.max_members,
            "created_at": category.created_at,
            "updated_at": category.updated_at,
        }


def _loads_b64url(value: str) -> Any:
    return json.loads(_b64url_decode(value).decode("utf-8"))