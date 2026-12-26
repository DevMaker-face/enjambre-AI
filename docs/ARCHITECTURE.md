# Arquitectura de MUR

## 1. Principios

1. **Local-first**: cada MUR es una instancia autónoma con su propio
   backend, base de datos, identidad, memoria, registro social, motor
   cognitivo, configuración de proveedores y cola de tareas. No existe
   ninguna base de datos central con identidades, memorias o relaciones.
2. **Monolito modular por nodo**: los paquetes `mur_*` son límites de
   responsabilidad, no servicios. Un nodo = un proceso FastAPI.
3. **Seguridad desde el núcleo**: identidad criptográfica, autenticación
   mutua y cifrado AEAD extremo a extremo son parte del transporte, no
   un añadido.
4. **Cooperación sin confianza ciega**: toda tarea delegada se ejecuta
   con recursos del ejecutor y se entrega con evidencia verificable.
5. **Gobernanza con límites duros**: las políticas solo pueden apretar;
   los límites de seguridad (bloqueos, no-ejecución-remota, privacidad,
   topes de colaboración) viven en código.

## 2. Componentes

### apps/node (mur_node)

Monolito modular de cada instancia:

- `container.py` — `NodeContainer`: cablea todos los servicios, registra
  los handlers de mensajería y gestiona el ciclo de vida (arranque,
  mDNS, motor de tareas, apagado).
- `app.py` — aplicación FastAPI: API REST local (token Bearer por
  instancia), WebSocket `/ws/node` (handshake criptográfico), PWA
  estática opcional, mapeo de errores de dominio a códigos HTTP.
- `api/` — routers REST por dominio (system, identity, social,
  messaging, cognition, cooperation, memory, providers).
- `config.py` — configuración env + `node_config.json` persistente.
- `__main__.py` — CLI `python -m mur_node`.

### packages (límites de responsabilidad)

| Paquete | Responsabilidad | Depende de |
|---------|-----------------|------------|
| `mur_kernel` | ids, canonical JSON, reloj, config atómica, Base/UnitOfWork/migraciones, EventBus, protocolos (LocalIdentity, EventSink), errores | — |
| `mur_security` | primitivas (Ed25519/X25519/HKDF/AES-GCM), `SecureSession`, handshake MUR-HS-V1, `SecretsStore` | kernel |
| `mur_identity` | perfil, ciclo de vida de claves, persistencia, archivo MURKEY1 cifrado | kernel, security |
| `mur_observability` | eventos de actividad, incidentes, métricas, logging JSON | kernel |
| `mur_memory` | recuerdos (5 categorías), privacidad, retención, búsqueda FTS5/LIKE | kernel |
| `mur_governance` | políticas validadas, decisiones por acción, límites duros | kernel |
| `mur_social` | relaciones (máquina de estados), invitaciones firmadas, presentaciones, bloqueos | kernel, security, governance |
| `mur_transport` | envelope versionado + esquemas, sesiones WS, entrega con ACK/reintentos/dedup, rate limit, reconexión, historial | kernel, security |
| `mur_discovery` | mDNS (anuncio/escucha LAN), huellas de verificación | kernel |
| `mur_providers` | adaptadores (OpenAI/Anthropic/Gemini/Ollama/simulador), registro, enrutador, circuit breaker, presupuestos | kernel, security |
| `mur_cognition` | intérprete/planificador, herramientas, evaluador, motor de tareas persistente, objetivos | kernel, memory, providers |
| `mur_knowledge` | conocimiento con procedencia/permisos, recepción con atribución | kernel, governance, memory |
| `mur_cooperation` | coordinación/ejecución de colaboraciones, entrega verificada, cancelación, ciclos | kernel, social, governance, cognition, transport, providers |

Regla de dependencias: `mur_kernel` no importa ningún otro paquete
`mur_*`; los demás forman un DAG (ver ADR-001).

## 3. Flujos principales

### 3.1 Nacimiento de un MUR (primer arranque)

```
NodeConfig → NodeContainer
  ├─ migraciones Alembic (SQLite del data_dir)
  ├─ IdentityStore.load_or_create: claves Ed25519+X25519, mur_id derivado,
  │   perfil, identity.json + keys.json (0600)
  ├─ token de API REST (generado, api_token 0600)
  ├─ servicios de dominio (governance, memory, social, knowledge,
  │   providers con simulador por defecto, budget, cognition, goals,
  │   cooperation, transport)
  └─ start(): motor de tareas + mDNS + bind de loop a cooperation
```

### 3.2 Descubrimiento y conexión

```
A: create_invitation → código firmado (payload canónico + Ed25519)
B: join(código) → parse_invitation verifica firma/caducidad
   → discover(A) → mark_pending → CONNECTION_REQUEST (sesión cifrada)
A: _on_connection_request
   → anti-suplantación (perfil.mur_id == sesión; no auto-conexión)
   → huella mDNS (TOFU) si existe
   → social.handle_connection_request (cross-check de clave registrada)
   → ¿política auto_accept + invitación válida? → CONNECTION_ACCEPT + CONNECTED
   → si no → PENDING (decisión del usuario vía API/UI)
B: CONNECTION_ACCEPT → CONNECTED (ambos grafos)
```

El descubrimiento (mDNS/invitación/presentación) nunca implica conexión
automática: la aceptación exige política explícita o decisión del usuario.

**mDNS firmado:** el anuncio TXT incluye `mur_id`, huella (`fp`), clave
pública Ed25519 (`ik`), nombre, timestamp (`ts`), nonce y firma Ed25519
(`sig`). El descubridor verifica la firma, la antigüedad del anuncio
(<=300s), el anti-replay de nonce y que la huella corresponde a la clave
antes de registrar al par como `DISCOVERED`. Un anuncio alterado,
retransmitido o con huella inconsistente se descarta con incidente de
seguridad. Zeroconf corre en su propio hilo (`use_asyncio=False`) para no
bloquear el loop asyncio del nodo.

### 3.3 Entrega de mensaje

```
send(to, type, payload)
  → build_envelope (validación de esquema, id, ts, expiración opcional)
  → ensure_connection (sesión establecida o dial+handshake)
  → session.seal (AEAD, seq++) → frame {"t":"enc","c":cid,"s":seq,"d":...}
  → receptor: rate limit → abrir frame (seq estricto) → validar envelope
    → dedup por id → ACK inline → handler desacoplado (create_task)
  → emisor: espera ACK (timeout) → reintentos con re-sellado → DeliveryFailed
```

### 3.4 Colaboración delegada

```
A (coordinador): tarea con assigned_mur_id=B y goal_id
  → evento task.pending_delegation → request_collaboration
  → gobernanza (presupuesto, profundidad, participantes, ciclos, bloqueos)
  → capacidad de B verificada contra su anuncio
  → COLLAB_REQUEST {task, budget, deadline, depth, path, participants}
B (ejecutor): _evaluate_request
  → bloqueos → ciclos (path) → profundidad → participantes → capacidad
    → presupuesto (tarea + diario) → tiempo → permisos (auto_accept o usuario)
  → COLLAB_RESPONSE accept|reject|postpone
  → accept: tarea local con id = id de A (correlación), owner=A, depth+1
  → ejecución con el motor propio de B + su propio proveedor
  → TASK_DELIVERY {result, evidence} (evidencia: hashes prompt/response,
    proveedor, modelo, executed_at)
A: verify_delegation (esquema + coherencia de hashes + ids)
  → record_delegated_result → COMPLETED → integración del objetivo
```

La evidencia distingue ejecución real de afirmaciones: el verificador
recalcula `sha256(output)` y lo contrasta con `response_hash` declarado;
una salida sin evidencia o con hash inconsistente se rechaza y se
registra incidente.

### 3.5 Recuperación tras reinicio

- La identidad y las relaciones se recargan desde el data_dir.
- El motor de tareas reencola `RUNNING` (si la fecha límite no venció),
  marca `EXPIRED` las caducadas y **nunca reprocesa `COMPLETED`**
  (resultado grabado; idempotencia por estado).
- Las sesiones se restablecen automáticamente: al caer una conexión, el
  nodo reintenta con backoff exponencial (`reconnect_backoff_base` ×
  2^(intento-1), tope `max_reconnect_backoff`) salvo que el par esté
  bloqueado o se haya cerrado localmente; al volver el par en el mismo
  endpoint se rehace el handshake MUR-HS-V1 con cross-check de clave.
  Si no hay reconexión, la entrega siguiente vuelve a dialar bajo demanda.

## 3.6 Autorización de tráfico entrante

- Mensajes, conocimiento (compartir/consultar/responder) y solicitudes de
  colaboración solo se aceptan de pares con relación `CONNECTED`.
- Los pares `BLOCKED` se rechazan siempre con incidente; los desconocidos
  o pendientes se descartan con incidente (`_on_message`,
  `_on_knowledge_*`, `_evaluate_request`).
- Compartir conocimiento exige además permiso `share` en el ítem y
  decisión favorable de gobernanza (`share_data`).

## 4. Persistencia

SQLite (WAL) por instancia con Alembic (migración baseline
`438c9232abf8`). Tablas: `memories`, `policies`, `activity_events`,
`incidents`, `relationships`, `invitations`, `presentations`,
`provider_configs`, `provider_usage`, `goals`, `tasks`,
`collab_sessions`, `knowledge_items`, `messages`.

Archivos del data_dir: `identity.json` (perfil público), `keys.json`
(0600), `api_token` (0600), `secrets.json` (0600), `node_config.json`,
`mur.db`, `logs/mur.log` (JSON lines rotatorio).

## 5. Interfaz

PWA mobile-first (React + TypeScript + Vite + Tailwind) que consume la
API REST local. Navegación inferior (Inicio, Red, Mensajes, Colaborar,
Más), instalable en Android/iOS (manifest + service worker) y con
estructura preparada para envoltura Capacitor sin cambiar código. La
lógica de seguridad crítica vive exclusivamente en el backend.

## 6. Infraestructura auxiliar

- **mDNS** (LAN): anuncios firmados con Ed25519 (`mur_id`, huella,
  clave pública `ik`, nombre, timestamp, nonce y firma). Zeroconf corre
  en su propio hilo/loop (`use_asyncio=False`); el nodo funciona sin mDNS.
  El descubridor verifica firma, antigüedad, anti-replay y correspondencia
  huella/clave antes de registrar al par como `DISCOVERED` (nunca conecta
  automáticamente).
- **Señalización** (`infrastructure/signaling`): servicio OPCIONAL de
  reenvío de frames entre nodos identificados por `mur_id`. Mantiene
  conexiones WebSocket persistentes y reenvía frames (`{"to": ...,
  "frame": ...}`) sin interpretarlos. No almacena identidades privadas,
  no ve contenido descifrado (AEAD E2E) y no registra IPs como prueba
  de identidad. Endpoints `/health` y `/nodes` para monitoreo. Fuera del
  alcance del MVP (ver docs/SECURITY.md § Conectividad remota).
- **Modo relay** (`packages/transport/mur_transport`): cuando
  `MUR_RELAY_ENDPOINT` está configurado, el transporte reenvía frames
  cifrados a través del servidor de señalización en lugar de dialar
  directamente al par. El handshake MUR-HS-V2 ocurre end-to-end; el
  relay solo ve frames cifrados. Implementado pero no validado entre
  redes independientes (requiere servidor de señalización, STUN/TURN
  externos).
- **Rotación de claves de sesión**: `MurTransport` soporta rotación
  periódica de claves mediante re-handshake MUR-HS-V2. Configurable vía
  `session_key_rotation_interval` en `TransportConfig`. Desactivado por
  defecto (intervalo 0). Cuando se activa, la conexión se cierra y se
  establece una nueva sesión con claves efímeras nuevas al superar el
  intervalo, proporcionando forward secrecy por rotación.

## 7. Decisiones

Las decisiones de arquitectura importantes están en `docs/adr/`:

- ADR-001: estructura del monorepositorio y paquete kernel.
- ADR-002: diseño de seguridad y transporte (MUR-HS-V1 y MUR-HS-V2 con PFS).
- ADR-003: modelos simulados vs reales y estrategia de pruebas.