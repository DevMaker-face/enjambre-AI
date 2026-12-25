# Guía: ejecutar y observar tres MURs independientes

Esta guía demuestra el ciclo completo de aceptación:

> existir → descubrirse → autenticarse → relacionarse → comunicarse →
> negociar → colaborar → resolver → compartir conocimiento → reutilizar
> experiencias

con **tres instancias independientes** (identidad, base de datos, memoria
y procesos separados).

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
| Alfa | 8101 | summarization | data-node8101 |
| Beta | 8102 | translation | data-node8102 |
| Gamma | 8103 | review | data-node8103 |

Token de cada nodo: archivo `api_token` en su data-dir (o en la consola
de arranque; con Docker: `docker exec mur-alfa cat /data/api_token`).

## 2. Crear los MURs (primer arranque)

Cada nodo crea su identidad automáticamente en el primer arranque:
claves Ed25519+X25519, `mur_id` derivado, perfil, memoria, políticas
seguras por defecto y proveedor simulador `sim-local` (determinista,
marcado como `[SIM]`). Renombra tu MUR desde la PWA (Más → Identidad) o
vía API:

```powershell
Invoke-RestMethod -Method Patch -Uri http://127.0.0.1:8101/api/identity `
  -Headers @{Authorization="Bearer $((Get-Content data-node8101\api_token))"} `
  -ContentType "application/json" -Body '{"name":"Alfa"}'
```

## 3. Descubrimiento y relaciones (invitación firmada)

1. **Alfa genera una invitación** (PWA → Red → Invitaciones, o API):
   ```
   POST http://127.0.0.1:8101/api/social/invitations
   {"endpoint": "ws://127.0.0.1:8101/ws/node", "expires_in_hours": 24, "max_uses": 2}
   ```
   Copia el `code` (firmado con la identidad de Alfa).
2. **Beta y Gamma usan el código** (PWA → Red → Unirse, o API):
   ```
   POST http://127.0.0.1:8102/api/social/connections/join  {"code": "..."}
   POST http://127.0.0.1:8103/api/social/connections/join  {"code": "..."}
   ```
   El código se verifica criptográficamente (firma Ed25519 + caducidad);
   se envía una CONNECTION_REQUEST por una sesión cifrada.
3. **Alfa decide**: por defecto la relación queda `PENDING` (la
   aceptación automática exige política explícita). Acéptala desde la PWA
   (Red → Contactos → pendientes) o:
   ```
   POST http://127.0.0.1:8101/api/social/connections/<mur_beta>/accept
   ```
   Ambas relaciones quedan `CONNECTED` y las capacidades anunciadas
   (translation de Beta, review de Gamma) son visibles en el grafo de Alfa.

> En LAN con mDNS habilitado, los nodos también se descubren solos
> (PWA → Red → Descubrimiento); el descubrimiento nunca conecta
> automáticamente.

## 4. Comunicarse

Beta → Alfa (PWA → Mensajes, o API):
```
POST http://127.0.0.1:8102/api/messages  {"to": "<mur_alfa>", "text": "hola Alfa"}
```
La entrega espera ACK; el historial queda en ambos nodos (local-first).

## 5. Objetivo distribuido con colaboración

Alfa recibe un objetivo que no resuelve solo y delega según capacidades:

```
# 1) Objetivo con una subtarea local (Alfa la resuelve con sim-local)
POST http://127.0.0.1:8101/api/goals
{"text": "Producir el informe verificado",
 "subtasks": [{"title": "Resumen", "instruction": "ECHO: RESUMEN-OK", "capability_hint": "summarization"}]}

# 2) Subtarea delegada a Beta (traducción)
POST http://127.0.0.1:8101/api/tasks
{"title": "Traducción", "instruction": "ECHO: TRADUCCION-OK", "goal_id": "<goal>",
 "capability_hint": "translation", "assigned_mur_id": "<mur_beta>", "budget_units": 2}

# 3) Subtarea delegada a Gamma (revisión)
POST http://127.0.0.1:8101/api/tasks
{"title": "Revisión", "instruction": "ECHO: REVISION-OK", "goal_id": "<goal>",
 "capability_hint": "review", "assigned_mur_id": "<mur_gamma>", "budget_units": 2}
```

Antes, habilita la aceptación automática de tareas en Beta y Gamma
(PWA → Más → Gobernanza, o API):
```
PUT .../api/governance/policy  {"changes": {"auto_accept_collabs": true}}
```

**Qué observar en la PWA (pestaña Colaborar):**
- COLLAB_REQUEST → evaluación en el ejecutor → COLLAB_RESPONSE accept.
- Beta/Gamma ejecutan con **sus propios** motores y proveedores.
- TASK_DELIVERY con evidencia (hashes prompt/response, proveedor, modelo).
- Alfa **verifica** la evidencia antes de integrar; el objetivo se cierra
  `COMPLETED` con las tres salidas integradas.
- Si un ejecutor entrega evidencia inconsistente, Alfa la rechaza y
  registra incidente (PWA → Más → Seguridad).

## 6. Conocimiento compartido

```
# Alfa publica y comparte con Beta
POST http://127.0.0.1:8101/api/knowledge
{"title": "Procedimiento de verificación", "body": "...", "permissions": ["use", "share"]}
POST http://127.0.0.1:8101/api/knowledge/<id>/share  {"peer_mur_id": "<mur_beta>"}
```
Beta lo recibe con procedencia y autoría (PWA → Más → Conocimiento) y lo
reutiliza en sus tareas (contexto con cita de origen).

## 7. Bloqueo (prevalece sobre todo)

```
POST http://127.0.0.1:8101/api/social/connections/<mur_gamma>/block
```
- La sesión activa se cierra de inmediato.
- Mensajes entrantes de Gamma se descartan con incidente de seguridad.
- Gamma no puede solicitar colaboración ni reconectar automáticamente.

## 8. Recuperación tras reinicio

Detén un nodo (cierra su ventana / `docker stop mur-beta`) y arráncalo de
nuevo con el mismo data-dir:
- la identidad (mur_id y claves) es la misma;
- las relaciones CONNECTED sobreviven;
- las tareas completadas siguen completadas (sin duplicación);
- las sesiones se restablecen bajo demanda.

## 9. Proveedores reales (opcional)

Por defecto todo usa el simulador determinista `sim-local` (marcado
`[SIM]`). Para usar modelos reales, configura un proveedor (PWA → Más →
Proveedores, o API) con su clave API:

```
POST http://127.0.0.1:8101/api/providers
{"name": "openai", "type": "openai", "base_url": "https://api.openai.com/v1",
 "api_key": "sk-...", "models": [{"id": "gpt-4o-mini", "tags": ["general"], "cost_units": 1}],
 "priority": 10, "privacy_tier": "cloud"}
POST http://127.0.0.1:8101/api/providers/openai/test  {"prompt": "ECHO: listo"}
```

Las claves son secretos: quedan en el almacén local (0600), se muestran
enmascaradas y nunca se transmiten entre MUR. Con Ollama local:
`MUR_OLLAMA_BASE_URL=http://127.0.0.1:11434` al arrancar el nodo.

## Comprobación automatizada

El mismo ciclo está cubierto por pruebas automatizadas:

```powershell
.venv\Scripts\python -m pytest tests/e2e -q   # tres procesos nodo reales
```