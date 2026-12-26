# Manual de instalación

## Requisitos

| Componente | Versión mínima | Notas |
|------------|----------------|-------|
| Python | 3.12 | probado con 3.13 (ARM64 y x64) |
| Node.js | 20 | solo para construir la PWA (`apps/web`) |
| Docker | 24 | opcional (demo de tres instancias) |
| SO | Windows 10+/Linux/macOS | probado en Windows 11 ARM64 |

## Instalación nativa (desarrollo)

```powershell
# 1. Clonar y entrar
cd mur

# 2. Entorno virtual
python -m venv .venv
.venv\Scripts\pip install --upgrade pip
.venv\Scripts\pip install -e ".[dev]"

# 3. Verificar
.venv\Scripts\python -m pytest -q        # 288 pruebas
```

### Arranque de un nodo

```powershell
.venv\Scripts\python -m mur_node --data-dir .\data-node1 --port 8101 --name MUR-01 --capabilities summarization
```

Salida esperada:

```
==============================================================
  MUR — MUR-01 (mur_xxxxxxxxxxxxxxxxxxxxxxxx)
  API REST local : http://127.0.0.1:8101/api
  WebSocket nodo : ws://127.0.0.1:8101/ws/node
  Token API      : <token>
  (también en .\data-node1\api_token)
  Data dir       : ...\data-node1
==============================================================
```

El token se genera en el primer arranque y persiste en
`<data_dir>\api_token`. Sin `--token` explícito, cada instancia tiene
su propio token.

### Variables de entorno (opcional)

Ver `.env.example`. Las más usadas:

| Variable | Efecto |
|----------|--------|
| `MUR_DATA_DIR` | directorio de datos de la instancia |
| `MUR_HOST` / `MUR_PORT` | enlace de la API (default 127.0.0.1) |
| `MUR_API_TOKEN` | fija el token (si no, se genera) |
| `MUR_MDNS_ENABLED` | descubrimiento LAN (default true) |
| `MUR_NAME`, `MUR_CAPABILITIES`, `MUR_INTERESTS` | perfil inicial del MUR |
| `MUR_LLM_PLANNING` | descomposición de objetivos con LLM (default false) |
| `MUR_PROVIDER_OPENAI_KEY` etc. | claves de proveedores (secretos) |
| `MUR_OLLAMA_BASE_URL` | registra proveedor Ollama local automáticamente |

## Instalación con Docker (tres instancias)

```bash
docker compose up --build
```

- MUR-01: http://127.0.0.1:8101 · MUR-02: http://127.0.0.1:8102 · MUR-03: http://127.0.0.1:8103
- Token de cada nodo: `docker exec mur-01 cat /data/api_token` (`mur-02`, `mur-03`)
- Cada nodo sirve su propia PWA en su puerto.
- mDNS está desactivado en compose (las redes bridge de Docker no
  tienen multicast): el descubrimiento entre nodos se hace con
  invitaciones firmadas (ver THREE_MUR_GUIDE.md).

> Nota: en la máquina de desarrollo de este MVP no hay Docker
> instalado; la ruta verificada es la nativa (`scripts/run_three.ps1`).
> El Dockerfile y el compose siguen la misma estructura de códigos.

## PWA (frontend)

```bash
cd apps/web
npm install
npm run dev        # desarrollo (proxy /api -> VITE_PROXY_TARGET, default 8101)
npm run build      # producción -> dist/ (el nodo la sirve si existe)
npm run test       # Vitest
npm run test:e2e   # Playwright (requiere instalar navegadores: npx playwright install)
```

Configuración en `.env` de `apps/web`:

```
VITE_API_BASE=http://127.0.0.1:8101
VITE_API_TOKEN=<token del nodo>   # opcional; si falta, la app pregunta el token
```

### Android (Capacitor)

El APK debug se compiló correctamente desde el código actual (`apps/web/android/app/build/outputs/apk/debug/app-debug.apk`), pero **no se pudo instalar ni validar la comunicación real** porque `adb` no está disponible y no hay dispositivo/emulador conectado. Para validar:

1. Instalar Android Studio y configurar un emulador o conectar un dispositivo.
2. Ejecutar `npm run build` y `npx cap sync` en `apps/web`.
3. Ejecutar `.\gradlew.bat assembleDebug` en `apps/web/android` (requiere `ANDROID_HOME`).
4. Instalar con `adb install app-debug.apk`.
5. Configurar `VITE_API_BASE` para apuntar al nodo MUR (p. ej. `http://10.0.2.2:8101` en emulador, `http://192.168.1.50:8101` en dispositivo físico en LAN).

## Instalación en Linux

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
scripts/run_three.sh        # tres instancias en background
.venv/bin/pytest -q         # pruebas
```

## Solución de problemas

| Síntoma | Causa/solución |
|---------|----------------|
| `401 token de API inválido` | token incorrecto; ver `<data_dir>\api_token` |
| El nodo no arranca: puerto ocupado | cambia `--port` o libera el puerto |
| mDNS no descubre nada | multicast bloqueado (VPN/firewall/Docker bridge); usa invitaciones |
| `pip install -e .` falla en cryptography | usa Python 3.12/3.13 con wheel disponible; evita versiones sin wheel para tu plataforma |
| La PWA no carga | `npm run build` en apps/web, o `npm run dev` con proxy al nodo |