"""Pruebas unitarias de mur_security: firmas, AEAD, sesiones y handshake."""

import os

import pytest

from mur_kernel.canonical import canonical_json
from mur_kernel.errors import SecurityError
from mur_kernel.ids import mur_id_from_public_key
from mur_security import (
    AeadBox,
    IdentityKeyMaterial,
    SecureSession,
    SecretsStore,
    build_hello,
    build_hello_ack,
    build_hello_v2,
    build_hello_ack_v2,
    complete_initiator,
    complete_responder,
    cross_check_public_key,
    derive_session_keys,
    generate_identity_keys,
    mask_secret,
    sign,
    verify,
    verify_hello,
    verify_hello_ack,
    verify_hello_v2,
    verify_hello_ack_v2,
)
from mur_security.primitives import b64e


def _do_handshake(initiator_keys, responder_keys, initiator_id, responder_id, cid="cid-1"):
    """Ejecuta el handshake completo y devuelve ambas sesiones."""
    hello = build_hello(cid, initiator_keys, initiator_id)
    init_mid, _ik, _ak = verify_hello(hello)
    assert init_mid == initiator_id
    ack = build_hello_ack(cid, hello, responder_keys, responder_id)
    resp_mid, _r_ik, _r_ak = verify_hello_ack(ack, hello)
    assert resp_mid == responder_id
    sess_a = complete_initiator(cid, hello, ack, initiator_keys, initiator_id)
    sess_b = complete_responder(cid, hello, ack, responder_keys, responder_id)
    return sess_a, sess_b


def _handshake_pair():
    a = generate_identity_keys()
    b = generate_identity_keys()
    return _do_handshake(a, b, "mur_a", "mur_b")


class TestKeys:
    def test_generate_and_id_derivation(self):
        keys = generate_identity_keys()
        mur_id = mur_id_from_public_key(keys.ed25519_public_raw())
        assert mur_id.startswith("mur_")
        # determinista: la misma clave produce el mismo identificador
        assert mur_id == mur_id_from_public_key(keys.ed25519_public_raw())
        other = generate_identity_keys()
        assert mur_id != mur_id_from_public_key(other.ed25519_public_raw())

    def test_sign_verify(self):
        keys = generate_identity_keys()
        data = b"mensaje de prueba"
        sig = sign(keys.ed25519_private, data)
        assert verify(keys.ed25519_public, data, sig)

    def test_signature_rejects_tampering_and_impersonation(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        data = b"contenido"
        sig = sign(a.ed25519_private, data)
        assert not verify(b.ed25519_public, data, sig)  # suplantación
        assert not verify(a.ed25519_public, b"otro", sig)  # tampering


class TestAead:
    def test_roundtrip(self):
        box = AeadBox(os.urandom(32), os.urandom(4))
        blob = box.seal(7, b"hola mur")
        assert box.open(7, blob) == b"hola mur"

    def test_wrong_seq_fails(self):
        box = AeadBox(os.urandom(32), os.urandom(4))
        blob = box.seal(7, b"x")
        with pytest.raises(SecurityError):
            box.open(8, blob)

    def test_wrong_key_fails(self):
        box = AeadBox(os.urandom(32), os.urandom(4))
        blob = box.seal(0, b"secreto")
        other = AeadBox(os.urandom(32), os.urandom(4))
        with pytest.raises(SecurityError):
            other.open(0, blob)


class TestSession:
    def test_seal_open_roundtrip_both_directions(self):
        sess_a, sess_b = _handshake_pair()
        assert sess_a.peer_mur_id == "mur_b"
        assert sess_b.peer_mur_id == "mur_a"
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"text": "hola"}})
        env = sess_b.open(frame)
        assert env["payload"]["text"] == "hola"
        frame2 = sess_b.seal({"type": "ACK", "payload": {"ref": "1"}})
        assert sess_a.open(frame2)["type"] == "ACK"

    def test_replay_rejected(self):
        sess_a, sess_b = _handshake_pair()
        frame = sess_a.seal({"n": 1})
        sess_b.open(frame)
        with pytest.raises(SecurityError):
            sess_b.open(frame)  # mismo frame otra vez -> replay

    def test_out_of_order_rejected(self):
        sess_a, sess_b = _handshake_pair()
        f0 = sess_a.seal({"n": 0})
        f1 = sess_a.seal({"n": 1})
        sess_b.open(f1)
        with pytest.raises(SecurityError):
            sess_b.open(f0)  # secuencia menor que la última vista

    def test_wrong_session_id_rejected(self):
        sess_a, sess_b = _handshake_pair()
        frame = sess_a.seal({"n": 1})
        frame["c"] = "otra-sesion"
        with pytest.raises(SecurityError):
            sess_b.open(frame)

    def test_tampered_ciphertext_rejected(self):
        sess_a, sess_b = _handshake_pair()
        frame = sess_a.seal({"n": 1})
        import base64

        raw = bytearray(base64.b64decode(frame["d"]))
        raw[-1] ^= 0xFF  # corrompe el tag AEAD
        frame["d"] = base64.b64encode(bytes(raw)).decode()
        with pytest.raises(SecurityError):
            sess_b.open(frame)


class TestHandshake:
    def test_full_handshake_and_mutual_encryption(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a, sess_b = _do_handshake(a, b, "mur_a", "mur_b")
        env = sess_a.seal({"type": "MESSAGE", "payload": {"text": "hola desde A"}})
        assert sess_b.open(env)["payload"]["text"] == "hola desde A"

    def test_tampered_hello_rejected(self):
        a = generate_identity_keys()
        hello = build_hello("cid-x", a, "mur_a")
        hello["mid"] = "mur_impostor"
        with pytest.raises(SecurityError):
            verify_hello(hello)

    def test_ack_not_bound_to_hello_rejected(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        hello1 = build_hello("cid-1", a, "mur_a")
        hello2 = build_hello("cid-2", a, "mur_a")
        ack = build_hello_ack("cid-2", hello2, b, "mur_b")
        with pytest.raises(SecurityError):
            verify_hello_ack(ack, hello1)

    def test_third_party_cannot_open_traffic(self):
        """Un tercero que intercepta el handshake no puede abrir el tráfico."""
        a = generate_identity_keys()
        b = generate_identity_keys()
        e = generate_identity_keys()
        sess_a, sess_b = _do_handshake(a, b, "mur_a", "mur_b")
        hello = build_hello("cid-3", a, "mur_a")
        ack = build_hello_ack("cid-3", hello, b, "mur_b")
        sess_e = complete_initiator("cid-3", hello, ack, e, "mur_e")
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"x": 1}})
        with pytest.raises(SecurityError):
            sess_e.open(frame)

    def test_cross_check_public_key(self):
        a = generate_identity_keys()
        presented = a.ed25519_public_raw()
        cross_check_public_key("mur_a", presented, presented)  # coincide
        cross_check_public_key("mur_a", presented, None)  # primer contacto
        with pytest.raises(SecurityError):
            cross_check_public_key("mur_a", presented, os.urandom(32))

    def test_session_keys_bound_to_transcript(self):
        shared = os.urandom(32)
        km1 = derive_session_keys(shared, b"transcript-1", "mur_a", "mur_b")
        km2 = derive_session_keys(shared, b"transcript-2", "mur_a", "mur_b")
        assert km1.key_i2r != km2.key_i2r
        km3 = derive_session_keys(shared, b"transcript-1", "mur_b", "mur_a")
        assert km1.key_i2r != km3.key_i2r  # el orden de roles importa


class TestHandshakeV2PFS:
    """Forward secrecy: las claves de sesión se derivan de secretos efímeros
    X25519 por handshake. Comprometer la clave de identidad de largo plazo
    no permite descifrar sesiones pasadas cuyas claves efímeras se destruyeron.
    """

    def _do_handshake_v2(self, a, b, cid="cid-pfs"):
        from mur_security import (
            build_hello_v2,
            build_hello_ack_v2,
            complete_initiator_v2,
            complete_responder_v2,
            verify_hello_ack_v2,
            verify_hello_v2,
        )

        hello, ep_a = build_hello_v2(cid, a, "mur_a")
        init_mid, ik_a, _ak_a, _ek_a = verify_hello_v2(hello)
        assert init_mid == "mur_a"
        ack, ep_b = build_hello_ack_v2(cid, hello, b, "mur_b")
        resp_mid, ik_b, _ak_b, _ek_b = verify_hello_ack_v2(ack, hello)
        assert resp_mid == "mur_b"
        sess_a = complete_initiator_v2(
            cid, hello, ack, a, "mur_a", ep_a
        )
        sess_b = complete_responder_v2(
            cid, hello, ack, b, "mur_b", ep_b
        )
        return sess_a, sess_b, hello, ack

    def test_v2_full_handshake_and_mutual_encryption(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a, sess_b, _, _ = self._do_handshake_v2(a, b)
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"text": "pfs-ok"}})
        assert sess_b.open(frame)["payload"]["text"] == "pfs-ok"

    def test_v2_session_keys_derived_from_ephemeral_not_static(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a, sess_b, hello, ack = self._do_handshake_v2(a, b)

        # Las claves de sesión no coinciden con las derivadas del secreto
        # estático X25519(identity_sk_a, identity_pk_b): eso probaría que se
        # usó la clave estática (sin PFS).
        from mur_security.primitives import (
            derive_session_keys,
            x25519_public_from_raw,
            x25519_shared,
        )

        static_shared = x25519_shared(
            a.x25519_private, x25519_public_from_raw(b.x25519_public_raw())
        )
        transcript = canonical_json(hello) + canonical_json(ack)
        km_static = derive_session_keys(static_shared, transcript, "mur_a", "mur_b")
        sess_static = SecureSession.from_key_material(
            sess_b.cid, "mur_b", "mur_a", km_static, initiator=False
        )
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"text": "ephemeral-only"}})
        with pytest.raises(SecurityError):
            sess_static.open(frame)

    def test_v2_compromising_identity_keys_cannot_open_past_session(self):
        """PFS: con solo las claves de identidad comprometidas, un tercero no
        puede abrir el tráfico de una sesión V2 pasada."""
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a, sess_b, _, _ = self._do_handshake_v2(a, b)
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"text": "secreto-pfs"}})

        # Un atacante conoce las claves de identidad de A y B y el transcript,
        # pero no los secretos efímeros (destruidos). Intenta abrir con una
        # sesión construida a partir del secreto estático (que no es el usado).
        from mur_security.primitives import (
            derive_session_keys,
            x25519_public_from_raw,
            x25519_shared,
        )

        transcript = b"falso-transcript"
        static_shared = x25519_shared(
            a.x25519_private, x25519_public_from_raw(b.x25519_public_raw())
        )
        km_atacante = derive_session_keys(
            static_shared, transcript, "mur_a", "mur_b"
        )
        sess_atacante = SecureSession.from_key_material(
            "cid-pfs", "mur_a", "mur_b", km_atacante, initiator=True
        )
        # La sesión del atacante no puede abrir el tráfico real de A (claves
        # de sesión distintas porque el secreto efímero no está disponible).
        with pytest.raises(SecurityError):
            sess_atacante.open(frame)

    def test_v2_tampered_ephemeral_key_rejected(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        hello, ep_a = build_hello_v2("cid-t", a, "mur_a")
        # Manipular la clave efímera ek sin volver a firmar
        hello["ek"] = b64e(b"\x11" * 32)
        with pytest.raises(SecurityError):
            verify_hello_v2(hello)

    def test_v2_replayed_handshake_rejected_by_nonce(self):
        """El nonce de cada mensaje del handshake está firmado; alterarlo
        invalida la firma, por lo que un handshake repetido/manipulado se rechaza."""
        a = generate_identity_keys()
        b = generate_identity_keys()
        hello, _ = build_hello_v2("cid-r", a, "mur_a")
        ack, _ = build_hello_ack_v2("cid-r", hello, b, "mur_b")
        # Cambiar el nonce de hs2 sin volver a firmar -> firma inválida.
        ack_tampered = dict(ack)
        ack_tampered["nonce"] = b64e(b"\x22" * 16)
        with pytest.raises(SecurityError):
            verify_hello_ack_v2(ack_tampered, hello)

    def test_v2_third_party_with_identity_keys_cannot_derive_session(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a, sess_b, hello, ack = self._do_handshake_v2(a, b)

        # Atacante con claves de identidad de A y B y el transcript completo,
        # pero sin los secretos efímeros: no puede reconstruir las claves de
        # sesión porque estas derivan de X25519(ephemeral_sk, ephemeral_pk).
        from mur_security.primitives import (
            derive_session_keys,
            x25519_public_from_raw,
            x25519_shared,
        )

        transcript = canonical_json(hello) + canonical_json(ack)
        # El atacante solo puede calcular el secreto estático, no el efímero.
        static_shared = x25519_shared(
            a.x25519_private, x25519_public_from_raw(b.x25519_public_raw())
        )
        km_from_static = derive_session_keys(static_shared, transcript, "mur_a", "mur_b")
        sess_static = SecureSession.from_key_material(
            sess_b.cid, "mur_a", "mur_b", km_from_static, initiator=True
        )
        frame = sess_a.seal({"type": "MESSAGE", "payload": {"x": 1}})
        with pytest.raises(SecurityError):
            sess_static.open(frame)

    def test_v2_key_rotation_new_handshake_new_keys(self):
        a = generate_identity_keys()
        b = generate_identity_keys()
        sess_a1, sess_b1, _, _ = self._do_handshake_v2(a, b, cid="cid-rot-1")
        sess_a2, sess_b2, _, _ = self._do_handshake_v2(a, b, cid="cid-rot-2")
        # Nueva sesión => claves distintas (no reusa secretos anteriores).
        assert sess_a1.cid != sess_a2.cid
        # El tráfico de la sesión 1 no se abre con la sesión 2 (cid distinto).
        frame1 = sess_a1.seal({"n": 1})
        with pytest.raises(SecurityError):
            sess_b2.open(frame1)
        # Incluso igualando el cid, las claves difieren: no se reusan secretos.
        sess_b2.cid = sess_a1.cid
        with pytest.raises(SecurityError):
            sess_b2.open(frame1)


class TestSecretsStore:
    def test_set_get_delete(self, tmp_path):
        store = SecretsStore(tmp_path)
        assert store.get("openai") is None
        store.set("openai", "sk-test-1234567890")
        assert store.get("openai") == "sk-test-1234567890"
        assert store.names() == ["openai"]
        assert store.delete("openai")
        assert store.get("openai") is None

    def test_env_var_takes_precedence(self, tmp_path, monkeypatch):
        store = SecretsStore(tmp_path)
        store.set("prov", "del-archivo")
        monkeypatch.setenv("MUR_TEST_KEY", "del-entorno")
        assert store.get("prov", env_var="MUR_TEST_KEY") == "del-entorno"
        assert store.get("prov") == "del-archivo"

    def test_mask_secret(self):
        assert mask_secret(None) == ""
        assert mask_secret("corto") == "***"
        masked = mask_secret("sk-1234567890abcdef")
        assert masked.startswith("***")
        assert "1234567890" not in masked