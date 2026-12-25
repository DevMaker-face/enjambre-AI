# MUR para Android (Capacitor)

La app móvil de MUR es una **PWA móvil-first** (React + TypeScript + Vite +
Tailwind) envolvida con **Capacitor** para generar un APK instalable en
Android. No se usa React Native: la lógica de la app es idéntica a la PWA,
y Capacitor la ejecuta dentro de una WebView nativa.

> Esta máquina de desarrollo no tiene Android Studio/SDK instalado, por lo
> que aquí **no se compila el APK**. El scaffold queda listo para compilarlo
> en cualquier máquina con Android Studio.

## Requisitos

- Node 20+ y npm (ya instalados en el proyecto)
- Android Studio con SDK de Android, emulador o dispositivo físico
- Java JDK 17 (incluido con Android Studio)

## Estructura

```
apps/web/
├── capacitor.config.ts       # Configuración de Capacitor (appId dev.mur.app)
├── android/                  # Proyecto nativo Android (generado por Capacitor)
├── dist/                     # Build de la PWA (servido localmente en la app)
├── package.json              # Scripts android:add, android:prepare, android:open, android:build
└── .env.example              # VITE_API_BASE absoluta para Android
```

## Flujo de desarrollo (una sola vez)

```bash
cd apps/web

# 1. Instalar dependencias de Capacitor (ya hecho en el repo)
npm install

# 2. Añadir la plataforma Android (ya hecho en el repo)
npm run android:add

# 3. Configurar la URL del nodo (obligatorio en Android)
#    Edita .env y define VITE_API_BASE con la URL absoluta del nodo:
#      Emulador en este PC   : http://10.0.2.2:8101
#      Dispositivo LAN       : http://192.168.1.50:8101
cp .env.example .env
# edita .env y pon VITE_API_BASE=http://10.0.2.2:8101 (o la IP de tu nodo)
```

## Compilar y ejecutar

```bash
cd apps/web

# Build de la PWA + sincronizar con Android
npm run android:prepare

# Abrir en Android Studio (para ejecutar en emulador o dispositivo)
npm run android:open
```

Desde Android Studio:
1. Selecciona un emulador o conecta un dispositivo físico (depuración USB activada).
2. Pulsa **Run** ▶️ para compilar e instalar el APK.
3. Generar APK firmado: **Build → Generate Signed Bundle / APK**.

## Nota sobre la API en Android

La app se sirve desde `file://` (WebView local), no desde un servidor HTTP, por lo que
**no puede usar rutas relativas** como `/api/...`. Debes definir `VITE_API_BASE`
con la URL absoluta del nodo MUR antes de `npm run android:prepare`.

El token de API del nodo se pide en la pantalla de acceso de la app y se guarda en
`localStorage` del dispositivo.

## Limitaciones

- No hay notificaciones push (pendiente: `@capacitor/push-notifications`).
- No hay sincronización en segundo plano (la app consulta la API al abrirse).
- El mDNS del nodo no alcanza al emulador; usa la IP directa del nodo.
- Generar el APK firmado requiere Android Studio y un keystore (no incluido en el repo).