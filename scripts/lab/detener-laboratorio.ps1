# ============================================================
# MUR Laboratorio Windows 11 — detener servicios
#
# Detiene: servidor de señalización y tres nodos MUR-01/02/03
# ============================================================
$ErrorActionPreference = "Continue"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

function Detener-Proceso {
    param([string]$Nombre)
    $pidFile = Join-Path $root ("logs\" + $Nombre + ".pid")
    if (Test-Path $pidFile) {
        $pid = Get-Content $pidFile -Encoding utf8
        try {
            $proc = Get-Process -Id $pid -ErrorAction Stop
            $proc.CloseMainWindow() | Out-Null
            Start-Sleep -Milliseconds 500
            if (-not $proc.HasExited) {
                $proc.Kill()
            }
            Write-Host ("{0} detenido (PID {1})" -f $Nombre, $pid)
        } catch {
            Write-Host ("{0}: no se encontró proceso con PID {1} (puede ya estar detenido)" -f $Nombre, $pid)
        }
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host ("{0}: no hay archivo de PID" -f $Nombre)
    }
}

Detener-Proceso "mur-01"
Detener-Proceso "mur-02"
Detener-Proceso "mur-03"
Detener-Proceso "signaling"

# También intentar detener por nombre de proceso (fallback)
Get-Process -Name "python" -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -like "*mur_node*" -or $_.Path -like "*uvicorn*"
} | ForEach-Object {
    Write-Host ("Deteniendo proceso python (PID {0})" -f $_.Id)
    $_.CloseMainWindow() | Out-Null
    Start-Sleep -Milliseconds 500
    if (-not $_.HasExited) { $_.Kill() }
}

Write-Host ""
Write-Host "Todos los servicios del laboratorio han sido detenidos."
