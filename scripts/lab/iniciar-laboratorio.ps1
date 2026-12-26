# ============================================================
# MUR Laboratorio Windows 11 — iniciar servicios base
#
# Arranca: servidor de señalización + tres nodos MUR-01/02/03
# Cada nodo tiene su propio data-dir, identidad, claves, DB y puerto.
# ============================================================
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "No se encontró .venv\Scripts\python.exe. Ejecuta primero la instalación del entorno."
    exit 1
}

# Función para iniciar un proceso en ventana separada y registrar su PID
function Iniciar-Servicio {
    param(
        [string]$Nombre,
        [string]$Argumentos,
        [string]$LogFile
    )
    Write-Host ("Iniciando {0} ..." -f $Nombre)
    $proc = Start-Process -FilePath $py -ArgumentList $Argumentos -WorkingDirectory $root `
        -WindowStyle Normal -PassThru
    $pidFile = Join-Path $root ("logs\" + $Nombre + ".pid")
    $proc.Id | Out-File -FilePath $pidFile -Encoding utf8
    Write-Host ("  PID: {0}  (log: {1})" -f $proc.Id, $LogFile)
    return $proc
}

# Crear directorios necesarios
New-Item -ItemType Directory -Force -Path "$root\logs" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\data-node8101" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\data-node8102" | Out-Null
New-Item -ItemType Directory -Force -Path "$root\data-node8103" | Out-Null

# 1. Servidor de señalización (opcional, para modo relay entre redes)
$signalArgs = @(
    "-m", "uvicorn", "infrastructure.signaling.server:app",
    "--host", "0.0.0.0", "--port", "8200"
)
$signalEnv = @{ MUR_SIGNALING_HOST = "0.0.0.0"; MUR_SIGNALING_PORT = "8200" }
foreach ($k in $signalEnv.Keys) { $env:$k = $signalEnv[$k] }
$signalProc = Iniciar-Servicio -Nombre "signaling" -Argumentos ($signalArgs -join " ") -LogFile "logs\signaling.log"
Start-Sleep -Milliseconds 800

# 2. Nodo MUR-01 (PC)
$env:MUR_DATA_DIR = "$root\data-node8101"
$env:MUR_HOST = "0.0.0.0"
$env:MUR_PORT = "8101"
$env:MUR_NAME = "MUR-01"
$env:MUR_CAPABILITIES = "summarization"
$env:MUR_MDNS_ENABLED = "false"
# Descomenta la siguiente línea para usar relay de señalización:
# $env:MUR_RELAY_ENDPOINT = "ws://127.0.0.1:8200/signal/mur-01"
$n1 = Iniciar-Servicio -Nombre "mur-01" `
    -Argumentos ("-m", "mur_node", "--data-dir", "data-node8101", "--host", "0.0.0.0", "--port", "8101", "--name", "MUR-01", "--capabilities", "summarization", "--no-mdns") `
    -LogFile "logs\mur-01.log"
Start-Sleep -Milliseconds 600

# 3. Nodo MUR-02 (PC)
$env:MUR_DATA_DIR = "$root\data-node8102"
$env:MUR_HOST = "0.0.0.0"
$env:MUR_PORT = "8102"
$env:MUR_NAME = "MUR-02"
$env:MUR_CAPABILITIES = "translation"
$env:MUR_MDNS_ENABLED = "false"
# $env:MUR_RELAY_ENDPOINT = "ws://127.0.0.1:8200/signal/mur-02"
$n2 = Iniciar-Servicio -Nombre "mur-02" `
    -Argumentos ("-m", "mur_node", "--data-dir", "data-node8102", "--host", "0.0.0.0", "--port", "8102", "--name", "MUR-02", "--capabilities", "translation", "--no-mdns") `
    -LogFile "logs\mur-02.log"
Start-Sleep -Milliseconds 600

# 4. Nodo MUR-03 (PC)
$env:MUR_DATA_DIR = "$root\data-node8103"
$env:MUR_HOST = "0.0.0.0"
$env:MUR_PORT = "8103"
$env:MUR_NAME = "MUR-03"
$env:MUR_CAPABILITIES = "review"
$env:MUR_MDNS_ENABLED = "false"
# $env:MUR_RELAY_ENDPOINT = "ws://127.0.0.1:8200/signal/mur-03"
$n3 = Iniciar-Servicio -Nombre "mur-03" `
    -Argumentos ("-m", "mur_node", "--data-dir", "data-node8103", "--host", "0.0.0.0", "--port", "8103", "--name", "MUR-03", "--capabilities", "review", "--no-mdns") `
    -LogFile "logs\mur-03.log"

Write-Host ""
Write-Host "============================================================"
Write-Host " Servicios MUR laboratorio iniciados"
Write-Host "============================================================"
Write-Host "  Señalización : http://127.0.0.1:8200/health"
Write-Host "  MUR-01       : http://127.0.0.1:8101  (token: data-node8101\api_token)"
Write-Host "  MUR-02       : http://127.0.0.1:8102  (token: data-node8102\api_token)"
Write-Host "  MUR-03       : http://127.0.0.1:8103  (token: data-node8103\api_token)"
Write-Host ""
Write-Host "  Para detener: .\scripts\lab\detener-laboratorio.ps1"
Write-Host "  Para verificar: .\scripts\lab\verificar-laboratorio.ps1"
Write-Host "============================================================"
