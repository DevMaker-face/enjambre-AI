#!/usr/bin/env pwsh
# ============================================================================
# MUR - Script de construcción para Android (APK)
# ============================================================================
# Requisitos previos:
#   - Node.js instalado (https://nodejs.org/)
#   - Android Studio con SDK de Android y herramientas de línea de comandos
#   - Variable de entorno ANDROID_HOME configurada
#   - Un dispositivo Android conectado o un emulador configurado
#
# Pasos para compilar el APK:
#   1. Ejecutar este script: .\scripts\build-android.ps1
#   2. Abrir Android Studio con: .\scripts\open-android.ps1
#   3. En Android Studio: Build > Build Bundle(s) / APK(s) > Build APK(s)
#
# ============================================================================

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "=== MUR - Construcción para Android (APK) ===" -ForegroundColor Cyan

# Paso 1: Instalar dependencias si no existen
if (-not (Test-Path "node_modules")) {
    Write-Host "Instalando dependencias de npm..." -ForegroundColor Yellow
    & "C:\Program Files\nodejs\npm.cmd" install
    if ($LASTEXITCODE -ne 0) { throw "Error instalando dependencias" }
}

# Paso 2: Construir la PWA
Write-Host "Construyendo PWA..." -ForegroundColor Cyan
& "C:\Program Files\nodejs\npm.cmd" run build
if ($LASTEXITCODE -ne 0) { throw "Error construyendo la PWA" }

# Paso 3: Sincronizar con Capacitor Android
Write-Host "Sincronizando con Android (cap sync)..." -ForegroundColor Cyan
& "C:\Program Files\nodejs\npx.cmd" cap sync
if ($LASTEXITCODE -ne 0) { throw "Error en cap sync" }

# Paso 4: Preguntar si abrir en Android Studio
Write-Host ""
Write-Host "=== ¡Listo para compilar en Android Studio! ===" -ForegroundColor Green
Write-Host ""
Write-Host "El proyecto Android está listo en la carpeta: android/"
Write-Host ""
Write-Host "Pasos siguientes:"
Write-Host "  1. Ejecutar: .\scripts\open-android.ps1"
Write-Host "  2. En Android Studio: Build > Build Bundle(s) / APK(s) > Build APK(s)"
Write-Host "  3. El APK se generará en: android/app/build/outputs/apk/"
Write-Host ""
Write-Host "IMPORTANTE: Antes de compilar, configura la URL del nodo MUR:"
Write-Host "  Edita .env y establece VITE_API_BASE=http://<IP_DEL_NODO>:8101"
write-host "  Ejemplo: VITE_API_BASE=http://192.168.1.50:8101"
write-host "  Para emulador de Android: VITE_API_BASE=http://10.0.2.2:8101"
Write-Host ""
Write-Host "Luego ejecuta nuevamente: npm run build && npx cap sync"
