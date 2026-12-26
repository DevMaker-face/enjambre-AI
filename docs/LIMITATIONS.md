# Informe de limitaciones del MVP

Documento honesto de lo que el MVP **no** hace, por qué, y qué se
necesita para superarlo. Nada de esto bloquea los criterios de
aceptación, pero sí acota el alcance de la demo.

## 1. Seguridad y criptografía

| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| Seguridad hacia delante (PFS) | **Mitigado parcialmente (MUR-HS-V2).** Las claves de sesión se derivan de secretos X25519 efímeros por handshake, destruidos tras establecer la sesión. El compromiso de la clave de identidad de largo plazo no descifra sesiones pasadas. No hay Double Ratchet ni rotación automática periódica de claves dentro de una sesión larga. | Rotación periódica de claves efímeras dentro de sesión larga (Double Ratchet) |
| Confianza de primer uso (TOFU) sin CA ni web-of-trust | Un atacante con control del canal de invitación podría presentarse (mitigado por fingerprint verificable fuera de banda) | Directorio firmado, web-of-trust o verificación out-of-band de fingerprints |
| Secretos en disco con 0600 (sin cifrado en reposo con master-key) | Un atacante con acceso al usuario del sistema lee `secrets.json`/`keys.json` | Cifrado en reposo con passphrase/master-key; integración con keyring del SO |
| TLS opcional (demo en red local/bridge) | Metadatos (quién habla con quién, cuándo) visibles en la red local | wss:// con certificados en despliegues remotos; el contenido ya es AEAD E2E |
| API local con token único (sin usuarios ni roles) | Un token compartido da acceso total a esa instancia | Multi-usuario con roles y tokens por dispositivo |
| mDNS depende de multicast LAN | No funciona en Docker bridge ni LANs con multicast bloqueado (por eso la demo usa invitaciones). Los anuncios van firmados (Ed25519, ts, nonce, anti-replay) pero siguen siendo TOFU para identidades nuevas | mDNS sobre WAN es fuera de alcance; descubrimiento vía directorio opcional |
| Conectividad fuera de LAN (STUN/TURN/relay) | **No implementada en esta fase.** Los nodos solo se comunican en LAN/loopback o mediante invitaciones firmadas. Requeriría servidor de señalización, STUN y relay TURN, y pruebas entre redes independientes. | Integrar servicio de señalización + NAT traversal; documentar como trabajo futuro |
| Despliegue Docker validado | **No validado en esta fase.** Docker Desktop no está instalado en la máquina de desarrollo; `docker-compose.yml` se revisó por estructura pero no se ejecutó `docker compose up`. | Instalar Docker Desktop y validar `docker compose up --build` con los tres nodos |
| APK Android recompilado | **No recompilado en esta fase.** El APK debug de una sesión previa existe (`apps/web/android/app/build/outputs/apk/debug/app-debug.apk`) pero no se reconstruyó desde el código actual ni se validó la comunicación app↔nodo. | Recompilar con Capacitor/Android Studio y validar autenticación, persistencia y reconexión |

## 2. Conectividad y descentralización

| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| Sin NAT traversal (ICE/STUN/TURN) válido en infraestructura real | Conexiones remotas simétricas/CGNAT requieren configuración manual | Integrar ICE con STUN/TURN; el servicio de señalización y modo relay están implementados en el transporte pero requieren servidor de señalización, STUN y TURN externos para validarse entre redes independientes |
| El servicio de señalización no está desplegado | Los nodos se conectan directamente (LAN/bridge) | Desplegar `infrastructure/signaling/server.py` y configurar `MUR_RELAY_ENDPOINT` en cada nodo |
| Modo relay no probado entre redes independientes | No se puede declarar conectividad fuera de LAN como operativa | Pruebas reales con tres nodos en redes independientes, servidor de señalización accesible y credenciales STUN/TURN |
| Sin enrutamiento global ni DHT | El descubrimiento es LAN + invitaciones (decisión deliberada del MVP) | Directorio opcional firmado o DHT cuando se justifique |
| Sesiones punto a punto sin relay de mensajes store-and-forward | Si el par está offline, la entrega falla tras reintentos | Cola store-and-forward en un nodo relay confiable (fuera del modelo local-first actual) |

## 3. Despliegue y multiplataforma

| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| Docker Compose no ejecutado | `docker-compose.yml` revisado por estructura pero no validado realmente | Instalar Docker Desktop en Windows 11 y ejecutar `docker compose up --build` |
| APK Android compilado pero no instalado | `app-debug.apk` generado pero no se validó instalación, comunicación, autenticación ni persistencia | Instalar en emulador/dispositivo con `adb`, configurar `VITE_API_BASE`, probar conexión con nodo real |
| Rotación de claves durante sesiones largas | No implementada (PFS es por handshake, no continuo dentro de una sesión) | Diseño documentado: re-handshake MUR-HS-V2 periódico; no se implementó Double Ratchet por falta de garantía criptográfica verificable |


| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| SQLite por nodo (un escritor) | Concurrencia local suficiente; no escala a muchas tareas simultáneas pesadas | PostgreSQL por nodo o pool de writers; el ORM ya abstrae el motor |
| Sin réplica ni HA del data_dir | Pérdida del data_dir = pérdida de identidad (salvo export cifrado) | Backups del data_dir; réplica cifrada opcional |
| Deduplicación y rate limit en memoria | Se reinician con el nodo (ventanas cortas) | Persistir ventanas de dedup si se requiere tolerancia mayor |
| Integración de objetivos determinista (concatenación) | La fusión de salidas no usa LLM | Integración con LLM vía el enrutador (interfaz ya prevista) |

## 4. Inteligencia y modelos

## 3. Escalabilidad y persistencia

| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| Demo y pruebas usan el simulador determinista `sim-local` | No valida latencias/costos/calidad de modelos reales | Adaptadores OpenAI/Anthropic/Gemini/Ollama con ruta HTTP real validada contra stub local; la prueba contra endpoints oficiales es opt-in con clave del operador |
| Planificación por subtareas explícitas (LLM opcional) | La descomposición automática de objetivos depende de la calidad del plan LLM | Planificador LLM con verificación y fallback (esqueleto ya previsto en GoalInterpreter) |
| Validación cruzada entre MURs no es un flujo de UI dedicado | Existe como tipo de tarea (`kind=validate`) y protocolo genérico | Flujo dedicado de re-validación con cuotas y reputación |
| Aprendizaje operativo limitado (recuperar/reutilizar/evaluar) | No hay métricas de confianza entre pares ni reputación | Sistemas de reputación sobre experiencias verificables |
| Sin entrenamiento ni ajuste de pesos (por diseño) | — | Fuera de alcance deliberado del MVP |

## 5. Interfaz y producto

| Limitación | Impacto | Camino de mejora |
|------------|---------|------------------|
| PWA sin notificaciones push ni background | La UI necesita estar abierta para ver actividad en vivo (polling) | Web Push + service worker con sync |
| APK Android generado manualmente (Capacitor), sin publicación en tienda | La instalación requiere `adb install` del APK debug | Pipeline de firma/release y distribución |
| Un dispositivo/nodo = una instancia de la app | Ver tres MURs requiere tres ventanas/perfiles | Selector de nodo en la app (multi-endpoint) |
| Sin avatares ni animaciones (por restricción del MVP) | Identidad visual mínima | Diseño de identidad cuando el producto lo valide |
| Búsqueda de memoria por tokens (FTS5/LIKE) | Sin semántica/vectorial | Embeddings locales cuando se justifique (la spec lo pospone) |

## 6. Verificación de "ejecución real"

La evidencia de entrega prueba **integridad y procedencia** (hashes
prompt/respuesta recalculables, proveedor, modelo, marca temporal,
indicador de simulación), no la **verdad semántica** del resultado. La
verificación semántica se aborda con validación cruzada entre MURs
(revisión por pares) y evaluadores, no con criptografía.

## 7. Lo que deliberadamente NO se construyó

- Blockchain, criptomoneda o consenso global (prohibido por la
  especificación del MVP).
- Entrenamiento distribuido de modelos.
- P2P global "automágico" (un WebSocket no lo es; se documenta en
  SECURITY.md § Conectividad remota).
- Ejecución remota arbitraria de código (bloqueada por gobernanza dura).