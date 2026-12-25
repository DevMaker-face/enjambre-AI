#!/usr/bin/env pwsh
# ============================================================================
# MUR - Abrir proyecto en Android Studio
# ============================================================================
# Abre el proyecto de Android en Android Studio para compilar el APK.
# ============================================================================

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "Abriendo proyecto Android en Android Studio..." -ForegroundColor Cyan

# Intentar abrir con Android Studio
$androidStudioPaths = @(
    "C:\Program Files\Android\Android Studio\bin\studio64.exe",
    "C:\Program Files (x86)\Android\Android Studio\bin\studio64.exe",
    "C:\Users\${env:USERNAME}\AppData\Local\Programs\Android\Android Studio\bin\studio64.exe"
)

$studioPath = $null
foreach ($path in $androidStudioPaths) {
    if (Test-Path $path) {
        $studioPath = $path
        break
    }
}

if ($studioPath) {
    & $studioPath "android" | Out-Null
    Write-Host "Android Studio abierto con el proyecto MUR." -ForegroundColor Green
    Write-Host ""
    Write-Host "En Android Studio:"
    Write-Host "  1. Build > Build Bundle(s) / APK(s) > Build APK(s)"
    Write-Host "  2. El APK se genera en: android/app/build/outputs/apk/"
    Write-Host ""
    Write-Host "IMPORTANTE: Antes de compilar, configura VITE_API_BASE en .env:"
    Write-Host "  VITE_API_BASE=http://<IP_DEL_NODO>:8101  (para dispositivo físico en LAN)"
    Write-Host "  VITE_API_BASE=http://10.0.2.2:8101         (para emulador de Android)"
    Write-Host ""
    Write-Host "Luego ejecuta: npm run build && npx cap sync"
} else {
    Write-Host "No se encontró Android Studio automáticamente." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Abre manualmente Android Studio y selecciona la carpeta:"
    Write-Host "  $PWD/android"
    Write-Host ""
    Write-Host "Luego ejecuta: npm run build && npx cap sync"
}
