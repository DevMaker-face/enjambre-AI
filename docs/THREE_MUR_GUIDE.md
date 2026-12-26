# Guía: ejecutar y observar tres MURs independientes (MUR-01, MUR-02, MUR-03)

Esta guía demuestra el ciclo completo de aceptación:

> existir → descubrirse → autenticarse → relacionarse → comunicarse →
> negociar → colaborar → resolver → compartir conocimiento → reutilizar
> experiencias

con **tres instancias independientes** llamadas **MUR-01**, **MUR-02** y
**MUR-03** (identidad, claves, base de datos, memoria y procesos separados).

## 1. Arrancar las tres instancias

**Windows:**
```powershell
scripts\run_three.ps1
```

**Linux/macOS:**
```bash
scripts/run_three.sh
```

**Docker:**
```bash
docker compose up --build
```

Quedan tres nodos:

| Nodo | Puerto | Capacidades | Data dir |
|------|--------|-------------|----------|
| MUR-01 | 8101 | summarization | data-node8101 |
| MUR-02 | 8102 | translation | data-node8102 |
| MUR-03 | 8103 | review | data-node8103 |

Token de cada nodo: archivo `api_token` en su data-dir (o en la consola
de arranque; con Docker: `docker exec mur-01 cat /data/api_token`,
`docker exec mur-02 cat /data/api_token`, `docker exec mur-03 cat /data/api_token`).

Cada nodo tiene su propio `data_dir` con `keys.json`, `identity.json`,
`mur.db`, `memories` y `api_token`; nada de esto se comparte con los
otros. MUR-01 no puede leer la base de datos ni la memoria privada de
MUR-02 o MUR-03.

## 2. Crear los MURs (primer arranque)

Cada nodo crea su identidad automáticamente en el primer arranque:
claves Ed25519+X25519, `mur_id` derivado, perfil, memoria, políticas
seguras por defecto y proveedor simulador `sim-local` (determinista,
marcado como `[SIM]`). El nombre ya es MUR-01/MUR-02/MUR-03; puedes
renombrarlo desde la PWA (Más → Identidad) o vía API:

```powershell
Invoke-RestMethod -Method Patch -Uri http://127.0.0.1:8101/api/identity `
  -Headers @{Authorization="Bearer $((Get-Content data-node8101\api_token))"} `
  -ContentType "application/json" -Body '{"name":"MUR-01"}'
```

## 3. Descubrimiento y relaciones (invitación firmada)

1. **MUR-01 genera una invitación** (PWA → Red → Invitaciones, o API):
   ```
   POST http://127.0.0.1:8101/api/social/invitations
   {"endpoint": "ws://127.0.0.1:8101/ws/node", "expires_in_hours": 24, "max_uses": 2}
   ```
   Copia el `code` (firmado con la identidad de MUR-01).
2. **MUR-02 y MUR-03 usan el código** (PWA → Red → Unirse, o API):
   ```
   POST http://127.0.0.1:8102/api/social/connections/join  {"code": "..."}
   POST http://127.0.0.1:8103/api/social/connections/join  {"code": "..."}
   ```
   El código se verifica criptográficamente (firma Ed25519 + caducidad);
   se envía una CONNECTION_REQUEST por una sesión cifrada.
3. **MUR-01 decide**: por defecto la relación queda `PENDING` (la
   aceptación automática exige política explícita). Acéptala desde la PWA
   (Red → Contactos → pendientes) o:
   ```
   POST http://127.0.0.1:8101/api/social/connections/<mur_02>/accept
   POST http://127.0.0.1:8101/api/social/connections/<mur_03>/accept
   ```
   Ambas relaciones quedan `CONNECTED` y las capacidades anunciadas
   (translation de MUR-02, review de MUR-03) son visibles en el grafo de
   MUR-01.

> En LAN con mDNS habilitado, los nodos también se descubren solos
> (PWA → Red → Descubrimiento). El anuncio mDNS incluye `mur_id`, huella
> y clave pública Ed25519 (propiedad `ik`); el descubrimiento registra al
> par como `DISCOVERED` y nunca conecta automáticamente.

## 4. Comunicarse

MUR-02 → MUR-01 (PWA → Mensajes, o API):
```
POST http://127.0.0.1:8102/api/messages  {"to": "<mur_01>", "text": "hola MUR-01"}
```
La entrega espera ACK; el historial queda en ambos nodos (local-first).
Solo se aceptan mensajes de pares con relación `CONNECTED`; los pares
bloqueados o desconocidos se descartan con incidente de seguridad.

## 5. Objetivo distribuido con colaboración

MUR-01 recibe un objetivo que no resuelve solo y delega según capacidades:

```
# 1) Objetivo con una subtarea local (MUR-01 la resuelve con sim-local)
POST http://127.0.0.1:8101/api/goals
{"text": "Producir el informe verificado",
 "subtasks": [{"title": "Resumen", "instruction": "ECHO: RESUMEN-OK", "capability_hint": "summarization"}]}

# 2) Subtarea delegada a MUR-02 (traducción)
POST http://127.0.0.1:8101/api/tasks
{"title": "Traducción", "instruction": "ECHO: TRADUCCION-OK", "goal_id": "<goal>",
 "capability_hint": "translation", "assigned_mur_id": "<mur_02>", "budget_units": 2}

# 3) Subtarea delegada a MUR-03 (revisión)
POST http://127.0.0.1:8101/api/tasks
{"title": "Revisión", "instruction": "ECHO: REVISION-OK", "goal_id": "<goal>",
 "capability_hint": "review", "assigned_mur_id": "<mur_03>", "budget_units": 2}
```

Antes, habilita la aceptación automática de tareas en MUR-02 y MUR-03
(PWA → Más → Gobernanza, o API):
```
PUT .../api/governance/policy  {"changes": {"auto_accept_collabs": true}}
```

**Qué observar en la PWA (pestaña Colaborar):**
- COLLAB_REQUEST → evaluación en el ejecutor → COLLAB_RESPONSE accept.
- MUR-02/MUR-03 ejecutan con **sus propios** motores y proveedores.
- TASK_DELIVERY con evidencia (hashes prompt/response, proveedor, modelo).
- MUR-01 **verifica** la evidencia antes de integrar; el objetivo se cierra
  `COMPLETED` con las tres salidas integradas.
- Si un ejecutor entrega evidencia inconsistente, MUR-01 la rechaza y
  registra incidente (PWA → Más → Seguridad).

## 6. Conocimiento compartido (solo con autorización y pares CONNECTED)

```
# MUR-01 publica y comparte con MUR-02
POST http://127.0.0.1:8101/api/knowledge
{"title": "Procedimiento de verificación", "body": "...", "permissions": ["use", "share"]}
POST http://127.0.0.1:8101/api/knowledge/<id>/share  {"peer_mur_id": "<mur_02>"}
```
MUR-02 lo recibe con procedencia y autoría (PWA → Más → Conocimiento) y lo
reutiliza en sus tareas (contexto con cita de origen). La memoria
`PRIVATE` nunca se comparte ni se expone por consultas remotas; compartir
con un par que no esté `CONNECTED` se rechaza.

## 7. Bloqueo (prevalece sobre todo)

```
POST http://127.0.0.1:8101/api/social/connections/<mur_03>/block
```
- La sesión activa se cierra de inmediato.
- Mensajes entrantes de MUR-03 se descartan con incidente de seguridad.
- MUR-03 no puede solicitar colaboración ni reconectar automáticamente.

## 8. Recuperación tras reinicio

Detén un nodo (cierra su ventana / `docker stop mur-02`) y arráncalo de
nuevo con el mismo data-dir y el mismo endpoint:
- la identidad (`mur_id` y claves) es la misma;
- las relaciones `CONNECTED` sobreviven;
- las tareas completadas siguen completadas (sin duplicación);
- la sesión se restablece automáticamente: el nodo que quedó vivo detecta
  la caída, reintenta con backoff exponencial y rehace el handshake
  cifrado cuando el par vuelve en el mismo endpoint; si no, se restablece
  bajo demanda al enviar el siguiente mensaje.

## 9. Proveedores reales (opcional)

Por defecto todo usa el simulador determinista `sim-local` (marcado
`[SIM]`). Para usar modelos reales, configura un proveedor (PWA → Más →
Proveedores, o API). Para OpenAI, Anthropic y Gemini basta con la clave
API: cada tipo usa su endpoint oficial por defecto. `base_url` es
opcional (útil para proxies o endpoints compatibles), y `timeout_seconds`
limita cada petición HTTP (60 s por defecto):

```
POST http://127.0.0.1:8101/api/providers
{"name": "openai", "type": "openai", "api_key": "sk-...",
 "models": [{"id": "gpt-4o-mini", "tags": ["general"], "cost_units": 1}],
 "priority": 10, "privacy_tier": "cloud", "timeout_seconds": 60}
POST http://127.0.0.1:8101/api/providers/openai/test  {"prompt": "ECHO: listo"}
```

Variantes:
```
{"name": "anthropic", "type": "anthropic", "api_key": "sk-ant-...",
 "models": [{"id": "claude-3-5-haiku-latest"}]}
{"name": "gemini", "type": "gemini", "api_key": "AIza...",
 "models": [{"id": "gemini-1.5-flash"}]}
{"name": "ollama", "type": "ollama", "base_url": "http://127.0.0.1:11434",
 "models": [{"id": "llama3.2"}]}
```

Las claves son secretos: quedan en el almacén local (0600), se muestran
enmascaradas y nunca se transmiten entre MUR. La ruta HTTP real de los
cuatro adaptadores está cubierta con un servidor stub local en
`tests/unit/test_providers_real_http.py`; la prueba contra los endpoints
oficiales requiere la clave real del operador y no se ejecuta por defecto.

## 10. Señalización y modo relay (conectividad fuera de LAN — opcional)

Por defecto, los tres MUR se comunican en LAN/loopback mediante conexión
WebSocket directa (`ws://<host>:<puerto>/ws/node`). Para conectar nodos
en redes independientes, se requiere:

1. **Servidor de señalización** desplegado y accesible desde todas las redes:
   ```powershell
   # En el servidor de señalización
   uvicorn server:app --port 8200
   # o con Docker (por crear): configurar MUR_SIGNALING_HOST y MUR_SIGNALING_PORT
   ```
2. **Configurar `MUR_RELAY_ENDPOINT`** en cada nodo MUR:
   ```powershell
   $env:MUR_RELAY_ENDPOINT="ws://signal-host:8200/signal/mur-01"
   .\scripts\run_three.ps1
   ```
3. **STUN/TURN** (para NAT traversal y relay cuando la conexión directa
   falle): configurar servidores STUN/TURN externos. No incluidos en este
   MVP; requieren infraestructura adicional.

**Estado:** el modo relay está implementado en `MurTransport` y el
servidor de señalización en `infrastructure/signaling/server.py`, pero
**no se ha validado entre redes independientes** (no hay servidor de
señalización, STUN ni TURN desplegado en la máquina de desarrollo). No
declarar conectividad fuera de LAN como operativa sin pruebas reales.

> El servidor de señalización solo reenvía frames cifrados y frames
> públicos de handshake; nunca accede a claves privadas ni contenido
> descifrado. Los endpoints declarados por los nodos no se usan como
> prueba de identidad (se verifica en el handshake MUR-HS-V2).

## 11. Comprobación automatizada

El mismo ciclo está cubierto por pruebas automatizadas:

```powershell
.venv\Scripts\python -m pytest tests/e2e -q          # tres procesos nodo reales
.venv\Scripts\python -m pytest tests/integration -q  # dos nodos reales, mDNS real, reconexión
```

## 11. Comprobación automatizada

El mismo ciclo está cubierto por pruebas automatizadas:

```powershell
.venv\Scripts\python -m pytest -q          # 280 pruebas: unit, integración, seguridad, e2e
.venv\Scripts\python -m pytest tests/e2e -q          # tres procesos nodo reales
.venv\Scripts\python -m pytest tests/integration -q  # dos nodos reales, mDNS real, reconexión
```

## 12. Scripts de laboratorio Windows 11

En `scripts/lab/` se incluyen scripts PowerShell para iniciar, detener y verificar los tres nodos MUR más el servidor de señalización en un PC Windows 11:

| Script | Propósito |
|--------|-----------|
| `scripts/lab/iniciar-laboratorio.ps1` | Arranca señalización (puerto 8200) + MUR-01/02/03 (puertos 8101-8103) |
| `scripts/lab/detener-laboratorio.ps1` | Detiene todos los servicios del laboratorio |
| `scripts/lab/verificar-laboratorio.ps1` | Comprueba salud de cada nodo y muestra sus `mur_id` |

Uso:
```powershell
# 1. Iniciar servicios
.\scripts\lab\iniciar-laboratorio.ps1

# 2. Verificar que están vivos y ver identidades
.\scripts\lab\verificar-laboratorio.ps1

# 3. Detener al terminar
.\scripts\lab\detener-laboratorio.ps1
```

Cada nodo usa su propio `data-dir` (`data-node8101`, `data-node8102`, `data-node8103`) con identidad, claves, DB y secretos independientes. Los logs se escriben en `logs/`.

## 13. Despliegue y Android — estado de validación

| Área | Estado | Nota |
|------|--------|------|
| Docker Compose | ⚠️ No validado | `docker-compose.yml` revisado por estructura, pero Docker Desktop no instalado en la máquina de desarrollo; no se pudo ejecutar `docker compose up` |
| APK Android | ⚠️ Compilado, no instalado | `app-debug.apk` generado (`apps/web/android/app/build/outputs/apk/debug/app-debug.apk`), pero no se pudo instalar ni validar comunicación real (`adb` no disponible, sin dispositivo/emulador) |
| Conectividad entre redes | ⚠️ No validada | Requiere servidor de señalización, STUN/TURN y pruebas entre redes independientes |

