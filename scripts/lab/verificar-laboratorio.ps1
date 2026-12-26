# ============================================================
# MUR Laboratorio Windows 11 — verificar servicios
#
# Comprueba que los tres nodos y el servidor de señalización
# respondan y muestra su identidad (mur_id) y estado.
# ============================================================
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$py = Join-Path $root ".venv\Scripts\python.exe"

function Verificar-Endpoint {
    param([string]$Url, [string]$Nombre)
    try {
        $response = Invoke-RestMethod -Uri $Url -Method Get -TimeoutSec 5
        Write-Host ("[OK] {0}: {1}" -f $Nombre, $Url)
        return $response
    } catch {
        Write-Host ("[FALLO] {0}: {1} - {2}" -f $Nombre, $Url, $_.Exception.Message)
        return $null
    }
}

Write-Host "============================================================"
Write-Host " Verificación de servicios MUR laboratorio"
Write-Host "============================================================"
Write-Host ""

# 1. Señalización
$signal = Verificar-Endpoint "http://127.0.0.1:8200/health" "Señalización"
if ($signal) { Write-Host ("  Nodos conectados: {0}" -f $signal.connected_nodes) }

# 2. MUR-01
$n1 = Verificar-Endpoint "http://127.0.0.1:8101/api/system/health" "MUR-01"
if ($n1) { Write-Host ("  mur_id: {0}  nombre: {1}  capacidades: {2}" -f $n1.mur_id, $n1.name, ($n1.capabilities -join ",")) }

# 3. MUR-02
$n2 = Verificar-Endpoint "http://127.0.0.1:8102/api/system/health" "MUR-02"
if ($n2) { Write-Host ("  mur_id: {0}  nombre: {1}  capacidades: {2}" -f $n2.mur_id, $n2.name, ($n2.capabilities -join ",")) }

# 4. MUR-03
$n3 = Verificar-Endpoint "http://127.0.0.1:8103/api/system/health" "MUR-03"
if ($n3) { Write-Host ("  mur_id: {0}  nombre: {1}  capacidades: {2}" -f $n3.mur_id, $n3.name, ($n3.capabilities -join ",")) }

# 5. Verificar identidades independientes
if ($n1 -and $n2 -and $n3) {
    $ids = @($n1.mur_id, $n2.mur_id, $n3.mur_id)
    $unicos = ($ids | Select-Object -Unique).Count
    Write-Host ""
    if ($unicos -eq 3) {
        Write-Host "[OK] Tres identidades independientes verificadas"
    } else {
        Write-Host "[FALLO] Se esperaban 3 identidades únicas, se encontraron {0}" -f $unicos
    }
}

Write-Host ""
Write-Host "============================================================"
Write-Host " Para leer el token de cada nodo:"
Write-Host "  Get-Content data-node8101\api_token"
Write-Host "  Get-Content data-node8102\api_token"
Write-Host "  Get-Content data-node8103\api_token"
Write-Host "============================================================"
