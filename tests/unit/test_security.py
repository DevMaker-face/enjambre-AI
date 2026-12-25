"""Pruebas unitarias de mur_security: firmas, AEAD, sesiones y handshake."""

import os

import pytest

from mur_kernel.errors import SecurityError
from mur_kernel.ids import mur_id_from_public_key
from mur_security import (
    AeadBox,
    SecureSession,
    SecretsStore,
    build_hello,
    build_hello_ack,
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
)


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