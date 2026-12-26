# Seguridad de MUR: diseño y modelo de amenazas

## 1. Activos a proteger

| Activo | Dónde vive | Protecciones |
|--------|-----------|--------------|
| Claves privadas (Ed25519, X25519) | `<data_dir>/keys.json` (0600) | nunca se transmiten, registran ni exportan sin cifrado |
| Identidad (mur_id, perfil) | `identity.json` | mur_id derivado de la clave pública; verificación fuera de banda por fingerprint |
| Memoria individual | `mur.db` (tabla memories) | privacidad PRIVATE por defecto; nunca compartible automáticamente |
| Secretos de proveedores | env o `secrets.json` (0600) | enmascarados en UI/logs; jamás en la DB ni en mensajes |
| Relaciones y bloqueos | `mur.db` | bloqueos prevalecen sobre todo tráfico y decisión |
| Token de API REST | `api_token` (0600) | Bearer en toda la API local; comparación en tiempo constante |

## 2. Criptografía (sin primitivas propias)

Todo se delega en la librería `cryptography` (versiones fijadas por
`pyproject.toml`):

- **Ed25519**: identidad y firmas (handshake, invitaciones).
- **X25519**: acuerdo de claves de sesión. **Las claves de firma nunca se
  reutilizan para cifrado** (separación explícita de claves).
- **HKDF-SHA256**: derivación de claves de sesión ligadas al transcript
  del handshake (salt = SHA-256 de `hs1||hs2`); una clave AEAD por
  dirección + prefijos de nonce únicos por sesión.
- **AES-256-GCM**: AEAD con nonce determinista `prefijo_sesion(4B) ||
  secuencia(8B)`. Sin reutilización de nonce: el prefijo cambia por
  sesión y la secuencia crece por mensaje.
- **scrypt + AES-256-GCM**: archivo de identidad exportada (MURKEY1),
  con AAD que vincula los parámetros del encabezado.

## 3. Handshake MUR-HS-V1 y MUR-HS-V2 (resumen)

**MUR-HS-V1** (estático-estático, sin PFS, conservado para compatibilidad controlada):
```
C → S: hs1 {cid, mid, ik, ak, ts, sig}     sig = Ed25519(sign, canonical(payload))
S → C: hs2 {cid, mid, ik, ak, ts, hs1, sig}
```

**MUR-HS-V2** (por defecto, con perfect forward secrecy):
```
C → S: hs1 {cid, mid, ik, ak, ek, ts, nonce, sig}
       sig = Ed25519(sign, canonical({"t":"MUR-HS1-V2", cid, mid, ik, ak, ek, ts, nonce}))
S → C: hs2 {cid, mid, ik, ak, ek, ts, hs1, nonce, sig}
       sig = Ed25519(sign, canonical({"t":"MUR-HS2-V2", cid, mid, ik, ak, ek, ts, hs1, nonce}))
```

donde `ik` es la clave pública Ed25519 de identidad (firma), `ak` la X25519 estática (solo cross-check de identidad) y `ek` la **X25519 efímera generada por handshake**. Las claves de sesión se derivan con HKDF-SHA256 a partir del secreto efímero compartido `X25519(ek_sk_local, ek_pk_peer)`, nunca de la clave estática. El secreto efímero se destruye al establecer la sesión. El transcript autenticado (hs1 hash en hs2, nonce firmado, roles e identificadores) impide sustitución, replay y suplantación. Un nodo V2 rechaza handshakes V1 (no degradación silenciosa a negociación insegura).

**Consecuencia de seguridad:** el compromiso posterior de una clave de identidad de largo plazo **no** permite descifrar sesiones pasadas cuyas claves efímeras fueron destruidas (PFS). Verificado en `tests/unit/test_security.py` (TestHandshakeV2PFS).

**Rotación de claves de sesión:** `MurTransport` soporta rotación periódica de claves mediante re-handshake MUR-HS-V2. Configurar `session_key_rotation_interval` (segundos) en `TransportConfig` o la variable de entorno correspondiente. Cuando el intervalo se supera, la conexión actual se cierra y se establece una nueva sesión con claves efímeras nuevas. El intervalo está desactivado por defecto (0). Las pruebas de rotación están en `tests/unit/test_transport.py` (TestSessionKeyRotation).

## 4. Modelo de amenazas

### Amenazas mitigadas

| Amenaza | Mitigación |
|---------|-----------|
| Suplantación de identidad en handshake | firmas Ed25519 + cross-check con claves registradas |
| Suplantación en solicitudes de conexión | perfil.mur_id debe coincidir con la identidad de la sesión; incidente `impersonation_attempt` |
| Replay de frames/capturas | secuencia estricta AEAD + dedup por envelope id |
| Mensajes caducados/reordenados | expiración opcional por envelope + secuencia creciente |
| Invitaciones falsas/tampered | firma Ed25519 del payload canónico + caducidad + revocación |
| Auto-conexión no autorizada | aceptación solo con política explícita + invitación válida, o decisión del usuario |
| Pares bloqueados | bloqueo prevalece: rechaza conexiones, colaboraciones y descarta mensajería entrante con incidente |
| Pares desconocidos o no conectados | mensajes, conocimiento y colaboraciones solo se aceptan de relaciones `CONNECTED`; el resto se descarta con incidente |
| Anuncio mDNS manipulado | el anuncio incluye la clave pública Ed25519 (`ik`); si la huella `fp` no corresponde a la clave o la clave es inválida, el par no se registra y se emite incidente `mdns_fingerprint_mismatch` |
| Suplantación de identidad en handshake | firmas Ed25519 + cross-check con claves registradas |
| Abuso de solicitudes | rate limit por par (token bucket 60/min por defecto) + strikes que cierran la conexión |
| Mensajes oversized | límite de tamaño por política (256 KiB por defecto) en frame y envelope |
| Ejecución remota arbitraria | prohibida en gobernanza (regla dura); solo herramientas locales en lista blanca |
| Fuga de secretos | claves API solo en env/secrets.json (0600); enmascaradas en UI; jamás en logs, DB, exportaciones ni mensajes; pruebas lo verifican |
| Memoria privada compartida | PRIVACY por defecto; `shareable()` excluye PRIVATE; regla dura en gobernanza |
| Resultados delegados fabricados | evidencia con hashes prompt/response recalculables por el verificador; entrega inconsistente → rechazo + incidente |
| Ciclos de delegación | `path` + tope de profundidad (configurable según política de gobernanza) + tope de participantes (configurable según política de gobernanza) |
| Acceso no autorizado a la API local | token Bearer por instancia (tiempo constante), generado en el primer arranque |
| Logs con secretos | logging JSON con enmascarado; prueba automática de no-filtración |

### Amenazas NO mitigadas (límites honestos)

- **Confianza de primer uso (TOFU)**: en el primer contacto, la clave se
  acepta porque la invitación/anuncio llegó por un canal fuera de banda.
  El fingerprint del perfil permite verificación humana; no hay CA ni
  web-of-trust en el MVP.
- **mDNS firmado pero TOFU para identidades nuevas**: los anuncios mDNS
  van firmados con Ed25519 (ts + nonce + anti-replay), por lo que no pueden
  ser alterados ni retransmitidos. Sin embargo, un atacante en la LAN puede
  anunciar una **identidad nueva** aún no conocida por el nodo (TOFU inicial);
  una vez registrada, cualquier anuncio posterior con huella/clave distinta
  se rechaza con incidente (`mdns_identity_incompatible`).
- **API local en loopback asume máquina confiable**: el token protege
  contra otros procesos/usuarios; no hay multi-usuario ni roles en el MVP.
- **SQLite un solo escritor**: la concurrencia se maneja con WAL y
  busy_timeout; no es una base distribuida (no lo pretende ser).
- **Secretos en disco 0600**: protegen contra otros usuarios del sistema,
  no contra un atacante con acceso al usuario. Cifrado en reposo con
  master-key es trabajo futuro.
- **TLS opcional**: el cifrado extremo a extremo (AEAD) cubre
  confidencialidad e integridad del contenido entre nodos incluso sin
  TLS. Para despliegues remotos se recomienda además TLS (wss://) para
  proteger metadatos y dificultar scraping trivial; el MVP demo usa red
  local/bridge.

## 5. Conectividad remota

El MVP está diseñado para **red local** (LAN o bridge de Docker). Un
WebSocket **no** es una solución automática de conectividad P2P universal:

- Detrás de NAT simétrica/CGNAT se requiere NAT traversal (ICE/STUN/TURN)
  o un relay confiable. El transporte MUR incluye un **modo relay** que
  reenvía frames cifrados a través de un servidor de señalización
  (`infrastructure/signaling/server.py`). El señalización solo ve frames
  cifrados y frames públicos de handshake; nunca accede a claves privadas
  ni contenido descifrado. El modo relay **no se ha validado entre redes
  independientes** (no hay servidor de señalización, STUN ni TURN
  desplegados en la máquina de desarrollo).
- El servicio de señalización reenvía frames sin interpretarlos y **no**
  implementa holes punching. Ambos nodos deben poder conectar al servidor
  de señalización.
- Despliegues remotos deben usar TLS (certificados válidos), firewall
  restrictivo y disponibilidad explícita del nodo.
- Las identidades y el cifrado E2E no dependen del relay: solo el
  transporte lo usa.
- El servidor de señalización no almacena identidades privadas, no decide
  relaciones sociales y no registra direcciones IP como prueba de identidad.
  Los endpoints son declarativos y se verifican criptográficamente en el
  handshake MUR-HS-V2.

## 6. Gobernanza: jerarquía no anulable

```
1. Restricciones de seguridad (código duro):   nunca anulables
2. Permisos del usuario (política persistida): solo aprietan
3. Políticas del MUR:                          solo aprietan
4. Acuerdos de colaboración:                   solo aprietan
5. Preferencias operativas:                    siempre por debajo
```

`GovernanceService.check` evalúa en ese orden. Las restricciones de
seguridad (no-ejecución-remota, privacidad, bloqueos, tamaño de mensaje,
rate limit) están en código y las pruebas verifican que ni las políticas
ni los acuerdos pueden excederlos. La cantidad de participantes y la
profundidad de delegación son configurables por el operador a través de
la política de gobernanza.

## 7. Verificación

- `tests/unit/test_security.py`: firmas, AEAD, sesiones, handshake V1 y
  V2 (PFS), suplantación, transcript binding, secretos. TestHandshakeV2PFS
  verifica que el compromiso de la clave de identidad no permite descifrar
  sesiones pasadas.
- `tests/unit/test_discovery.py`: propiedades TXT del anuncio mDNS
  (incluye clave pública, huella, firma, endpoint `/ws/node`),
  registro como `DISCOVERED` sin conexión automática, rechazo con
  incidente de anuncios con huella o clave manipuladas.
- `tests/integration/test_discovery_mdns.py`: anuncio y escucha mDNS
  reales en la LAN (best-effort; se omite si no hay multicast).
- `tests/security/`: ataques a nivel de nodo (tokens, invitaciones
  tampered/caducadas, fuga de secretos en logs/DB/UI, exportación
  cifrada, endurecimiento anti-suplantación en handlers).
- `tests/integration/test_two_nodes.py`: bloqueo prevalece sobre
  mensajería; relaciones solo por invitación aceptada; reconciliación
  automática tras caída del par en el mismo endpoint.
- `tests/unit/test_providers_real_http.py`: adaptadores HTTP reales
  (OpenAI, Anthropic, Gemini, Ollama) contra un stub local: cabeceras de
  autenticación, cuerpo, y clasificación de errores (auth, rate_limit,
  server, network, invalid, timeout); la clave nunca aparece en la
  configuración persistida.
- Prueba automática de que el export de identidad no contiene claves en
  claro ni la passphrase.