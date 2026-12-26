#!/usr/bin/env pwsh
# ============================================================================
# MUR - Script de prueba para Android
# ============================================================================
# Prueba que el backend del nodo esté accesible desde la red para la app móvil.
# ============================================================================

$ErrorActionPreference = "Stop"

Write-Host "=== MUR - Prueba de conectividad para Android ===" -ForegroundColor Cyan
Write-Host ""

# Obtener IP local
$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -match "^192\.168\." -or $_.IPAddress -match "^10\." } | Select-Object -First 1).IPAddress
if (-not $ip) {
    $ip = "127.0.0.1"
    Write-Host "No se detectó IP de red local. Usando localhost." -ForegroundColor Yellow
} else {
    Write-Host "IP de red local detectada: $ip" -ForegroundColor Green
}

$port = 8101
$url = "http://$ip:$port/api/system/health"

Write-Host ""
Write-Host "Probando conectividad al nodo MUR en: $url" -ForegroundColor Cyan
Write-Host ""

try {
    $response = Invoke-RestMethod -Uri $url -TimeoutSec 5 -ErrorAction Stop
    Write-Host "✓ Nodo MUR responde correctamente" -ForegroundColor Green
    Write-Host "  Estado: $($response.status)"
    Write-Host "  Nombre: $($response.name)"
    Write-Host "  Identidad: $($response.mur_id)"
    Write-Host ""
    Write-Host "Configura VITE_API_BASE=http://$ip:$port en .env antes de compilar la app Android."
} catch {
    Write-Host "✗ No se pudo conectar al nodo MUR en $url" -ForegroundColor Red
    Write-Host ""
    Write-Host "Pasos para solucionar:"
    Write-Host "  1. Inicia el nodo MUR con: .\..\..\scripts\run_three.ps1"
    Write-Host "     O manualmente: python -m mur_node --host 0.0.0.0 --port 8101 --name MUR-01 --capabilities summarization --no-mdns"
    Write-Host "  2. Asegúrate de que el firewall permita conexiones al puerto $port"
    Write-Host "  3. Vuelve a ejecutar este script"
}
