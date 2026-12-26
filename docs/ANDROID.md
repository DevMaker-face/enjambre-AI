# MUR para Android (Capacitor)

La app móvil de MUR es una **PWA móvil-first** (React + TypeScript + Vite +
Tailwind) envuelta con **Capacitor** para generar un APK instalable en
Android. No se usa React Native: la lógica de la app es idéntica a la PWA y
Capacitor la ejecuta dentro de una WebView nativa.

La app puede funcionar de dos formas:

1. **Cliente de un nodo MUR** (PC u otro dispositivo): se configura escaneando
   el QR del nodo (`mur://config?url=...&token=...`) o a mano.
2. **Nodo MUR en el propio móvil**: la APK lleva embebido el nodo Python
   (`apps/node` + `packages/*`) con **Chaquopy 17.2 (CPython 3.13)**. Al
   activarlo, el móvil sirve la API REST y el WebSocket `/ws/node` en la
   Wi-Fi local y es un nodo MUR real, igual que el de la PC.

## Requisitos (compilar el APK)

- Node 20+ y npm
- JDK 21 (AGP 9.x)
- Android SDK con `compileSdk 37` (minSdk 26) y `ANDROID_HOME` definido
- **Python 3.13 en el PATH** (Chaquopy lo usa para ejecutar `pip` al compilar;
  debe coincidir con la versión de Python embebida: 3.13)
- Dispositivo Android **arm64-v8a** (la APK solo empaqueta esa ABI)
- La primera compilación descarga el intérprete de Python, las wheels de
  Chaquopy y las dependencias de PyPI (~10 min); las siguientes usan caché.

## Compilar e instalar

```powershell
cd apps/web

# 1. Dependencias web y build de la PWA
npm install
npm run build

# 2. Sincronizar la PWA y los plugins con el proyecto Android
npx cap sync android

# 3. Compilar el APK (detener antes el daemon evita el lock de assets)
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
cd android
.\gradlew.bat --stop
.\gradlew.bat assembleDebug

# 4. Instalar en el dispositivo
adb install -r app\build\outputs\apk\debug\app-debug.apk
```

El APK se genera en `apps/web/android/app/build/outputs/apk/debug/app-debug.apk`.

## Nodo MUR embebido (móvil = nodo)

- **Código embebido sin duplicar**: `apps/web/android/app/build.gradle`
  (bloque `chaquopy { sourceSets ... }`) compila directamente `apps/node` y
  `packages/*` del repositorio como fuentes Python de la app.
- **Dependencias Python**: fijadas en el bloque
  `chaquopy { defaultConfig { pip { install ... } } }` del mismo archivo:
  `fastapi`, `starlette`, `pydantic 2.13.4`, `uvicorn`, `websockets`,
  `sqlalchemy 2.1.10`, `alembic`, `httpx`, `cryptography 42.0.8`, `qrcode`,
  `pillow 11.0.0` y sus dependencias transitivas (wheels puras de PyPI y
  nativas del índice de Chaquopy).
- **`pydantic-core` en Android**: no publica wheel Android en PyPI ni en el
  índice de Chaquopy. Se usa la wheel `arm64_v8a` `cp313` de
  `pydantic-core 2.46.4` (la que exige `pydantic 2.13.4`) guardada en
  `apps/web/android/app/wheels/` y cargada con
  `options "--find-links", <wheels>`. Origen y SHA-256 en
  `apps/web/android/app/wheels/LEEME.txt`.
- **mDNS**: `zeroconf` no está disponible en Android. El nodo móvil arranca
  con `mdns_enabled=False`; el descubrimiento se hace por QR/invitaciones y la
  conexión directa por IP de la LAN.
- **Base de datos**: el APK no incluye `alembic.ini`/`migrations`; el nodo usa
  `Base.metadata.create_all` con el mismo esquema (ver `NodeContainer`).
- **Datos del nodo** (identidad, `mur.db`, token): directorio privado de la
  app `filesDir/mur-node`. No se guarda nada en el repositorio.
- **Servicio en primer plano** (`NodoServicio`, tipo `specialUse`): muestra una
  notificación persistente y mantiene vivo el nodo con la app en segundo
  plano. Permisos: `INTERNET`, `ACCESS_NETWORK_STATE`, `ACCESS_WIFI_STATE`,
  `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_SPECIAL_USE`, `POST_NOTIFICATIONS`.
- **Plugin Capacitor `NodoLocal`** (`NodoLocalPlugin.java` + `NodoLocal.java`):
  `estado()`, `iniciar({name?, capabilities?, token?, port?})`, `detener()`.
  Arranca `mur_node.mobile` (uvicorn en `0.0.0.0:8101`, WebSocket
  `/ws/node`) en un hilo aparte y devuelve `url`, `lan_url`, `ws_endpoint`,
  `token`, `mur_id` y `nombre`.
- **IP anunciada**: `mur_node.netinfo.lan_ip()` elige la interfaz Wi-Fi/
  Ethernet real (`wlan*`, `eth*`, `ap*`) en lugar de la ruta por defecto, para
  no anunciar una VPN (`tun0`) ni loopback.

### Uso

1. Abrir la app → **Nodo en este móvil** → **Activar nodo en este móvil**. La
   app arranca el nodo, conecta la sesión a `http://127.0.0.1:8101` con el
   token del propio nodo y muestra su identidad.
2. En **Más → Nodo en este móvil** se ve el estado, la URL LAN, el endpoint
   WebSocket y el **QR de configuración**
   (`mur://config?url=http://<ip-lan>:8101&token=...`) para que otro móvil o
   la PC se conecten a este nodo.
3. **Detener nodo** apaga uvicorn, retira el servicio en primer plano y libera
   el puerto; la identidad, el token y la base quedan persistidos para el
   siguiente arranque.
4. Para conectar dos nodos entre sí se usa el flujo normal de invitaciones
   (uno crea la invitación y el otro se une con el código). Probado con el
   nodo de la PC (`MUR-7FE2A1`) y el nodo del móvil: ambos quedan
   `CONNECTED` sobre el WebSocket del móvil.

### Notas de seguridad

- El QR de configuración contiene el token de la API del nodo (igual que en
  la PC). No compartirlo ni commitear las imágenes `mur_node_qr*.png`
  (están en `.gitignore`).
- La API del nodo móvil viaja por `http://` en la LAN: usar solo en redes
  locales de confianza (ver `docs/SECURITY.md`).

## Estructura

```
apps/web/
├── capacitor.config.ts       # Configuración de Capacitor (appId dev.mur.app)
├── android/                  # Proyecto nativo Android (generado por Capacitor)
│   └── app/
│       ├── build.gradle      # Chaquopy, pip fijado y fuentes Python del nodo
│       ├── wheels/           # Wheel local de pydantic-core (ver LEEME.txt)
│       └── src/main/java/dev/mur/app/
│           ├── MainActivity.java
│           ├── NodoLocal.java        # Puente Java -> Python (mur_node.mobile)
│           ├── NodoLocalPlugin.java  # Plugin Capacitor "NodoLocal"
│           └── NodoServicio.java     # Servicio en primer plano
├── dist/                     # Build de la PWA (servido localmente en la app)
└── package.json              # Scripts android:add, android:prepare, android:open, android:build
```

## Limitaciones

- Solo ABI `arm64-v8a` (móviles actuales).
- Sin mDNS en Android: usar QR/invitaciones o IP directa de la LAN.
- El nodo móvil no ejecuta LLMs locales: el proveedor por defecto es el
  simulador; los proveedores reales requieren configurar claves.
- No hay notificaciones push del sistema (`@capacitor/push-notifications`).
- Generar un APK firmado de release requiere un keystore propio (no incluido
  en el repo).
