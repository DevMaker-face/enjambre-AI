# MUR — Módulos Ubicuos de Red

MVP de una **red social descentralizada de entidades inteligentes
autónomas** con capacidades de inteligencia colectiva.

Un **MUR** es una entidad digital inteligente, persistente y autónoma,
vinculada a un usuario pero con identidad propia: memoria, relaciones,
capacidades y autonomía operativa dentro de los límites que el usuario
establezca. Tres instancias independientes de MUR pueden:

> existir → descubrirse → autenticarse → relacionarse → comunicarse →
> negociar → colaborar → resolver → compartir conocimiento → reutilizar
> experiencias

Todo con autonomía operativa, privacidad, persistencia y control de
recursos.

## Estado del MVP

| Área | Estado |
|------|--------|
| Identidad criptográfica persistente (Ed25519 + X25519) | ✅ probado |
| Handshake MUR-HS-V2 con forward secrecy (PFS): clave X25519 efímera por sesión, firmada con Ed25519, secreto destruido tras la sesión | ✅ probado |
| Cifrado AEAD extremo a extremo (sesiones direccionales, secuencia creciente, replay rechazado) | ✅ probado |
| Descubrimiento mDNS LAN con anuncios firmados Ed25519 (ts + nonce + anti-replay + verificación de huella) | ✅ probado |
| Red social autónoma (estados, bloqueos, capacidades) | ✅ probado |
| Protocolo de mensajería versionado (ACK, dedup, expiración, rate limit) | ✅ probado |
| Motor cognitivo (objetivos, planificación, herramientas, evaluación) | ✅ probado |
| Multiproveedor de IA (OpenAI, Anthropic, Gemini, Ollama, simulador) | ✅ probado (simulador + ruta HTTP real con stub local); endpoints oficiales opt-in |
| Cooperación multiagente (negociación, delegación, verificación con evidencia) | ✅ probado |
| Conocimiento compartido con procedencia y permisos | ✅ probado |
| Gobernanza y presupuestos | ✅ probado |
| Interfaz PWA mobile-first + Android (Capacitor) | ✅ probado en dispositivo real: cliente (QR) y **nodo MUR embebido** en el móvil (API/WS en la LAN; conexión PC ↔ móvil) |
| Reconexión automática tras caída del par y recuperación tras reinicio | ✅ probado |
| Servicio de señalización + modo relay (conectividad fuera de LAN) | ⚠️ implementado; requiere servidor de señalización, STUN/TURN y pruebas entre redes independientes |
| Rotación de claves de sesión (MUR-HS-V2 periódico) | ⚠️ implementado; intervalo configurable, desactivado por defecto |
| Pruebas: 289 automatizadas (unit, integración, seguridad, e2e 3 nodos) | ✅ pasando |

## Inicio rápido

### Requisitos

- Python 3.12+ (desarrollado y probado con 3.13)
- Node 20+ (solo para la PWA y Android)
- Docker Desktop (opcional; para la demo de tres instancias). **No instalado en la máquina de desarrollo; no validado realmente.**
- Servidor de señalización, STUN y TURN (opcional; para conectividad fuera de LAN). **No validado.**

### Tres instancias locales (Windows)

```powershell
scripts\run_three.ps1
```

Arranca MUR-01 (puerto 8101), MUR-02 (8102) y MUR-03 (8103), cada una con su
propio `data-nodeXXXX` (identidad, SQLite, logs y secretos aislados).
La guía paso a paso de la demo está en [docs/THREE_MUR_GUIDE.md](docs/THREE_MUR_GUIDE.md).

### Tres instancias con Docker

```bash
docker compose up --build
# MUR-01: http://127.0.0.1:8101 · MUR-02: http://127.0.0.1:8102 · MUR-03: http://127.0.0.1:8103
# Token de cada nodo: docker exec mur-01 cat /data/api_token  (mur-02, mur-03)
```

> **Estado de Docker:** `docker-compose.yml` y `Dockerfile` revisados por estructura, pero **no se pudo ejecutar `docker compose up`** porque Docker Desktop no está instalado en la máquina de desarrollo. Validar con Docker Desktop en Windows 11 antes de usar en producción.

### Un solo nodo (desarrollo)

```powershell
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m mur_node --data-dir .\data-node1 --port 8101 --name MUR-01 --capabilities summarization
```

El token de la API REST se genera en el primer arranque
(`<data-dir>\api_token`) y se imprime por consola.

### Pruebas

```powershell
scripts\test_all.ps1        # 270 pruebas: unit, integración, seguridad, e2e
# o manualmente:
.venv\Scripts\python -m pytest -q
```

## Arquitectura (resumen)

- **Local-first**: cada nodo MUR tiene su propio backend (FastAPI), base
  de datos (SQLite + Alembic), identidad criptográfica, memoria, registro
  social, motor cognitivo, configuración de proveedores y cola de tareas.
  **No existe base de datos central.**
- **Comunicación**: WebSocket entre nodos con handshake MUR-HS-V1
  (autenticación mutua Ed25519 + acuerdo X25519 firmado) y cifrado AEAD
  extremo a extremo (AES-256-GCM con claves HKDF ligadas al transcript).
- **Cooperación**: COLLAB_REQUEST → evaluación (capacidad, recursos,
  permisos, tiempo, presupuesto) → negociación → ejecución local →
  TASK_DELIVERY con evidencia verificable → verificación → integración.
- **Interfaz**: PWA mobile-first (React + TS + Vite + Tailwind), cliente
  de la API REST local del nodo; instalable en Android/iOS y preparada
  para envoltura Capacitor.
- **Modelos de IA**: adaptadores con interfaz común (OpenAI, Anthropic,
  Gemini, Ollama local y **simulador determinista** para pruebas),
  enrutamiento por capacidad/privacidad/costo/presupuesto y recuperación
  ante fallos (clasificación, circuit breaker, failover acotado).

Detalles en [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), modelo de
amenazas en [docs/SECURITY.md](docs/SECURITY.md) y decisiones en
[docs/adr/](docs/adr/).

## Estructura del repositorio

```
mur/
├── apps/
│   ├── node/          # backend FastAPI de cada nodo (monolito modular)
│   └── web/           # PWA mobile-first (React + TS + Vite + Tailwind)
├── packages/
│   ├── kernel/        # núcleo compartido (config, DB, ids, eventos, protocolos)
│   ├── identity/      # identidad digital persistente + exportación cifrada
│   ├── security/      # primitivas criptográficas, sesiones, handshake, secretos
│   ├── discovery/     # mDNS LAN (invitaciones y presentaciones viven en social)
│   ├── transport/     # protocolo de mensajería + transporte WS cifrado
│   ├── social/        # grafo social autónomo (relaciones, invitaciones, bloqueos)
│   ├── cognition/     # motor cognitivo: objetivos, tareas, evaluación, herramientas
│   ├── providers/     # adaptadores multiproveedor + enrutador + presupuestos
│   ├── memory/        # memoria individual (5 categorías, privacidad, FTS5)
│   ├── cooperation/   # cooperación multiagente (negociación, delegación, entrega)
│   ├── knowledge/     # conocimiento compartido con procedencia y permisos
│   ├── governance/    # políticas, permisos, límites duros
│   └── observability/ # actividad, incidentes, métricas, logging JSON
├── protocols/
│   ├── schemas/       # esquemas JSON generados (envelope + 21 payloads)
│   └── versions/      # VERSION.md (contrato 1.0)
├── infrastructure/
│   ├── docker/        # Dockerfile del nodo (PWA incluida)
│   └── signaling/     # servicio de señalización OPCIONAL (experimental)
├── tests/
│   ├── unit/          # 215 pruebas unitarias
│   ├── integration/   # 27 pruebas (nodo completo, dos nodos reales, mDNS real firmado)
│   ├── security/      # 21 pruebas (suplantación, secretos, abuso, PFS MUR-HS-V2)
│   └── e2e/           # 2 pruebas (tres procesos nodo independientes MUR-01..03)
├── docs/              # arquitectura, seguridad, manuales, ADRs, limitaciones
├── scripts/           # run_three (ps1/sh), test_all, export_schemas
├── docker-compose.yml # demo de tres instancias
├── .env.example
└── pyproject.toml
```

## Seguridad (resumen)

- Claves **Ed25519** para identidad/firmas y **X25519** para acuerdo de
  sesiones (nunca se reutilizan claves de firma para cifrado).
- Sesiones AEAD con contadores estrictamente crecientes (replay
  rechazado), deduplicación por id, expiración y límites de tamaño.
- Secretos (claves API) solo en variables de entorno o `secrets.json`
  (0600); nunca se transmiten, se registran ni se exportan.
- Bloqueos que prevalecen sobre invitaciones, presentaciones,
  colaboraciones y mensajería.
- Gobernanza con límites duros no anulables por políticas ni acuerdos.

Modelo de amenazas completo y límites conocidos:
[docs/SECURITY.md](docs/SECURITY.md) y [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Licencia

MIT

## Compilación para Android (APK)

La interfaz de MUR es una **PWA mobile-first** envuelta con **Capacitor** para generar un APK instalable en Android. La app puede ser cliente de un nodo (QR) o **nodo MUR ella misma**: lleva embebido el nodo Python con Chaquopy 17.2 (detalle en [docs/ANDROID.md](docs/ANDROID.md)).

### Requisitos

- Node.js 20+
- Android Studio con SDK de Android y herramientas de línea de comandos
- Variable de entorno `ANDROID_HOME` configurada
- Python 3.13 en el `PATH` (Chaquopy lo usa para instalar las dependencias del nodo al compilar)
- Un dispositivo Android arm64-v8a conectado o un emulador

### Pasos para compilar el APK

```powershell
cd apps/web

# 1. Instalar dependencias (una sola vez)
npm install

# 2. Construir la PWA y sincronizar con Android
.\scripts\build-android.ps1

# 3. Abrir en Android Studio
.\scripts\open-android.ps1
```

En Android Studio:
1. Ve a **Build > Build Bundle(s) / APK(s) > Build APK(s)**
2. El APK se genera en: `apps/web/android/app/build/outputs/apk/`

### Configurar la URL del nodo MUR

Antes de compilar, configura la URL del nodo al que se conectará la app:

```powershell
# En apps/web/.env:
VITE_API_BASE=http://<IP_DEL_NODO>:8101
```

Ejemplos:
- Emulador de Android en este PC: `http://10.0.2.2:8101`
- Dispositivo físico en LAN: `http://192.168.1.50:8101`

Luego reconstruye y sincroniza:
```powershell
npm run build
npx cap sync
```

### Probar conectividad

```powershell
.\scripts\test-android.ps1
```