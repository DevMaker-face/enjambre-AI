"""Ciclo de vida de la identidad: creación, carga, actualización y archivo."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mur_kernel.clock import iso, utcnow
from mur_kernel.config import (
    ensure_dir,
    load_json,
    restrict_file_permissions,
    save_json_atomic,
)
from mur_kernel.errors import MurError, NotFound, SecurityError
from mur_kernel.ids import fingerprint, mur_id_from_public_key
from mur_identity.archive import export_archive, import_archive
from mur_identity.profile import (
    AVAILABILITY_ONLINE,
    DEFAULT_DESCRIPTION,
    MurProfile,
)
from mur_security.primitives import (
    IdentityKeyMaterial,
    b64d,
    b64e,
    ed25519_private_from_raw,
    generate_identity_keys,
    sign,
    x25519_private_from_raw,
)


def _generated_name() -> str:
    return "MUR-" + fingerprint(os.urandom(8).hex(), 6).upper()


@dataclass
class Identity:
    """Identidad viva de un MUR: perfil público + material de claves."""

    profile: MurProfile
    keys: IdentityKeyMaterial

    def sign(self, data: bytes) -> bytes:
        """Firma con la clave de identidad del MUR."""
        return sign(self.keys.ed25519_private, data)

    def public_profile(self) -> dict[str, Any]:
        return self.profile.to_dict()

    @property
    def mur_id(self) -> str:
        return self.profile.mur_id

    @property
    def ed25519_public_b64(self) -> str:
        return self.profile.public_key_ed25519

    @property
    def x25519_public_b64(self) -> str:
        return self.profile.public_key_x25519


class IdentityStore:
    """Persistencia de la identidad en el data_dir de la instancia.

    ``identity.json``: perfil público. ``keys.json``: claves privadas
    (0600). La identidad sobrevive a reinicios, actualizaciones y
    reconexiones; sólo se regenera si se borran ambos archivos o se
    importa un archivo de identidad.
    """

    PROFILE_FILE = "identity.json"
    KEYS_FILE = "keys.json"

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self._profile_path = self.data_dir / self.PROFILE_FILE
        self._keys_path = self.data_dir / self.KEYS_FILE

    def exists(self) -> bool:
        return self._profile_path.exists() and self._keys_path.exists()

    def load(self) -> Identity:
        if not self.exists():
            raise NotFound("no existe identidad en este data_dir")
        profile_data = load_json(self._profile_path)
        keys_data = load_json(self._keys_path)
        if not isinstance(profile_data, dict) or not isinstance(keys_data, dict):
            raise SecurityError("archivos de identidad corruptos")
        try:
            profile = MurProfile.from_dict(profile_data)
            ed_priv = ed25519_private_from_raw(b64d(keys_data["ed25519_seed"]))
            x_priv = x25519_private_from_raw(b64d(keys_data["x25519_seed"]))
            keys = IdentityKeyMaterial(
                ed25519_private=ed_priv,
                ed25519_public=ed_priv.public_key(),
                x25519_private=x_priv,
                x25519_public=x_priv.public_key(),
            )
        except (KeyError, ValueError, TypeError, MurError) as exc:
            raise SecurityError(f"identidad ilegible: {exc}") from exc
        # Coherencia: el mur_id debe derivarse de la clave pública presente.
        expected = mur_id_from_public_key(keys.ed25519_public_raw())
        if expected != profile.mur_id:
            raise SecurityError(
                "incoherencia entre identity.json y keys.json (mur_id no derivado de la clave)"
            )
        return Identity(profile=profile, keys=keys)

    def load_or_create(
        self,
        name: str | None = None,
        description: str | None = None,
        capabilities: list[str] | None = None,
        interests: list[str] | None = None,
    ) -> Identity:
        """Carga la identidad existente o crea una nueva (primer arranque)."""
        if self.exists():
            return self.load()
        keys = generate_identity_keys()
        mur_id = mur_id_from_public_key(keys.ed25519_public_raw())
        profile = MurProfile(
            mur_id=mur_id,
            name=name or _generated_name(),
            description=description or DEFAULT_DESCRIPTION,
            public_key_ed25519=b64e(keys.ed25519_public_raw()),
            public_key_x25519=b64e(keys.x25519_public_raw()),
            capabilities=capabilities or [],
            interests=interests or [],
            availability=AVAILABILITY_ONLINE,
        )
        identity = Identity(profile=profile, keys=keys)
        self.save(identity)
        return identity

    def save(self, identity: Identity) -> None:
        ensure_dir(self.data_dir)
        save_json_atomic(self._profile_path, identity.profile.to_dict())
        save_json_atomic(
            self._keys_path,
            {
                "ed25519_seed": b64e(identity.keys.ed25519_private_raw()),
                "x25519_seed": b64e(identity.keys.x25519_private_raw()),
            },
        )
        restrict_file_permissions(self._keys_path)

    def update_profile(self, identity: Identity, **changes: Any) -> Identity:
        """Actualiza campos públicos del perfil (nombre, descripción, capacidades...)."""
        profile = identity.profile
        for field_name in (
            "name",
            "description",
            "availability",
        ):
            if field_name in changes and changes[field_name] is not None:
                setattr(profile, field_name, changes[field_name])
        if changes.get("capabilities") is not None:
            profile.capabilities = list(changes["capabilities"])
        if changes.get("interests") is not None:
            profile.interests = list(changes["interests"])
        profile.updated_at = iso(utcnow())
        self.save(identity)
        return identity

    def export_archive(self, identity: Identity, passphrase: str) -> bytes:
        """Exporta la identidad cifrada con passphrase (nunca en claro)."""
        return export_archive(identity.keys, identity.public_profile(), passphrase)

    def import_archive(self, data: bytes, passphrase: str) -> Identity:
        """Importa una identidad desde archivo cifrado, reemplazando la actual."""
        keys, profile_data = import_archive(data, passphrase)
        profile = MurProfile.from_dict(profile_data)
        identity = Identity(profile=profile, keys=keys)
        self.save(identity)
        return identity