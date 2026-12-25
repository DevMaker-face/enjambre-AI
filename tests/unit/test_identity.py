"""Pruebas unitarias de mur_identity: persistencia, actualización y archivo cifrado."""

import pytest

from mur_kernel.errors import NotFound, SecurityError
from mur_identity import IdentityStore
from mur_identity.profile import MurProfile


@pytest.fixture
def store(tmp_path):
    return IdentityStore(tmp_path / "data")


class TestLifecycle:
    def test_create_then_reload_persists_identity(self, store):
        first = store.load_or_create(name="Alpha", capabilities=["translation"])
        assert first.profile.mur_id.startswith("mur_")
        again = store.load_or_create()
        assert again.mur_id == first.mur_id
        assert again.profile.name == "Alpha"
        assert again.profile.capabilities == ["translation"]
        assert again.ed25519_public_b64 == first.ed25519_public_b64
        assert again.x25519_public_b64 == first.x25519_public_b64

    def test_generated_name_when_omitted(self, store):
        identity = store.load_or_create()
        assert identity.profile.name.startswith("MUR-")

    def test_profile_update_persists(self, store):
        identity = store.load_or_create(name="Alpha")
        store.update_profile(
            identity,
            name="Alpha-2",
            capabilities=["summarize", "translate"],
            interests=["bioinformatics"],
        )
        reloaded = store.load()
        assert reloaded.profile.name == "Alpha-2"
        assert reloaded.profile.capabilities == ["summarize", "translate"]
        assert reloaded.profile.interests == ["bioinformatics"]

    def test_missing_identity_raises(self, store):
        with pytest.raises(NotFound):
            store.load()

    def test_corrupt_keys_file_rejected(self, store, tmp_path):
        store.load_or_create()
        keys_path = tmp_path / "data" / "keys.json"
        keys_path.write_text('{"ed25519_seed": "!!!no-base64!!!"}', encoding="utf-8")
        with pytest.raises(SecurityError):
            store.load()

    def test_keys_file_permissions_restricted_on_posix(self, store):
        import sys

        store.load_or_create()
        keys_path = store.data_dir / "keys.json"
        if sys.platform != "win32":
            import os

            assert oct(keys_path.stat().st_mode)[-3:] == "600"


class TestArchive:
    def test_export_import_roundtrip(self, tmp_path):
        src = IdentityStore(tmp_path / "src")
        identity = src.load_or_create(name="Beta", capabilities=["math"])
        archive = src.export_archive(identity, "correct-horse-battery")
        assert b"correct-horse-battery" not in archive  # la passphrase no aparece

        dst = IdentityStore(tmp_path / "dst")
        imported = dst.import_archive(archive, "correct-horse-battery")
        assert imported.mur_id == identity.mur_id
        assert imported.profile.name == "Beta"
        assert imported.profile.capabilities == ["math"]
        # la identidad importada puede firmar y se recarga igual
        assert dst.load().mur_id == identity.mur_id

    def test_wrong_passphrase_rejected(self, tmp_path):
        src = IdentityStore(tmp_path / "src")
        identity = src.load_or_create()
        archive = src.export_archive(identity, "passphrase-larga-1")
        dst = IdentityStore(tmp_path / "dst")
        with pytest.raises(SecurityError):
            dst.import_archive(archive, "passphrase-equivocada")

    def test_tampered_archive_rejected(self, tmp_path):
        src = IdentityStore(tmp_path / "src")
        identity = src.load_or_create()
        archive = src.export_archive(identity, "passphrase-larga-1")
        corrupted = bytearray(archive)
        # localiza el campo ct y altera un byte
        idx = bytes(archive).find(b'"ct"')
        corrupted[idx + 8] ^= 0xFF
        dst = IdentityStore(tmp_path / "dst")
        with pytest.raises(SecurityError):
            dst.import_archive(bytes(corrupted), "passphrase-larga-1")

    def test_weak_passphrase_rejected(self, tmp_path):
        src = IdentityStore(tmp_path / "src")
        identity = src.load_or_create()
        with pytest.raises(SecurityError):
            src.export_archive(identity, "corta")


class TestProfile:
    def test_wire_format(self, store):
        identity = store.load_or_create(name="Gamma")
        wire = identity.public_profile()
        assert wire["mur_id"] == identity.mur_id
        assert wire["name"] == "Gamma"
        assert wire["public_key"] == identity.ed25519_public_b64
        assert wire["protocol_version"] == "1.0"
        assert wire["availability"] == "ONLINE"
        assert "private" not in wire
        assert "seed" not in str(wire)

    def test_profile_roundtrip(self):
        profile = MurProfile(
            mur_id="mur_x",
            name="n",
            description="d",
            public_key_ed25519="k1",
            public_key_x25519="k2",
            capabilities=["c"],
        )
        restored = MurProfile.from_dict(profile.to_dict())
        assert restored.mur_id == profile.mur_id
        assert restored.public_key_x25519 == "k2"