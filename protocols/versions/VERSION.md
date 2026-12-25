# Versiones del protocolo MUR

## 1.0 (vigente)

### Envelope (mensajería)

Campos: `v` (versión), `id` (UUID único, idempotencia), `from`, `to`,
`type`, `ts` (ISO-8601 UTC), `conv_id` (opcional), `expires_at`
(opcional), `payload` (esquema por tipo), `auth` (información de
autenticación: modo de sesión; cid y secuencia viajan en la cabecera
del frame cifrado).

Límites: tamaño máximo configurable (por defecto 256 KiB), expiración
opcional, deduplicación por `id` (TTL 10 min), entrega al menos una vez
con ACK y reintentos acotados.

### Handshake MUR-HS-V1

- Identidad: Ed25519 (firmas). Acuerdo: X25519 (claves separadas).
- `hs1` (iniciador → respondedor): cid, mur_id, claves públicas, ts,
  firma Ed25519 sobre el payload canonizado.
- `hs2` (respondedor → iniciador): ídem + hash sha256 del `hs1`
  (binding de transcript) + firma.
- Claves de sesión: HKDF-SHA256 sobre el secreto ECDH con salt derivado
  del transcript; una clave AEAD por dirección.
- Cifrado: AES-256-GCM, nonce = prefijo de sesión (4 B) || secuencia
  (8 B, estrictamente creciente). Replay y reordenación se rechazan.
- Cross-check de claves públicas contra el registro social del nodo.

### Tipos de mensaje

Sistema: PING, PONG, ACK, ERROR, SESSION_CLOSE.
Social: CONNECTION_REQUEST, CONNECTION_ACCEPT, CONNECTION_REJECT,
PROFILE_UPDATE, CAPABILITY_ANNOUNCE, PRESENTATION, PRESENTATION_RESPONSE.
Conversación: MESSAGE.
Cooperación: COLLAB_REQUEST, COLLAB_RESPONSE, TASK_DELIVERY,
TASK_CANCEL, TASK_STATUS.
Conocimiento: KNOWLEDGE_SHARE, KNOWLEDGE_QUERY, KNOWLEDGE_RESPONSE.

Esquemas JSON por tipo en `protocols/schemas/` (generados con
`scripts/export_schemas.py`).

### Identidad

- `mur_id` = `"mur_" + sha256("mur-id|" + ed25519_pub_raw)[:32]`.
- Perfil de anuncio (contrato 1.0): mur_id, name, description,
  public_key (Ed25519 b64), public_key_x25519, capabilities, interests,
  availability, protocol_version.

### Reglas de compatibilidad

- Un nodo rechaza envelopes con `v` distinta de 1.0 (incidente de
  protocolo, mensaje descartado).
- Los handshake con versión no soportada abortan la conexión.
- Cambios aditivos (campos opcionales nuevos) no requieren bump de
  versión; cambios de semántica o eliminación sí.
- La versión del protocolo se anuncia en el perfil y en los anuncios
  mDNS (`v`).