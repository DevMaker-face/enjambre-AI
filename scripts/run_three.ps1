# ============================================================
# MUR — demo de tres instancias independientes (Windows)
#
# Crea el entorno si falta, arranca MUR-01/MUR-02/MUR-03 en ventanas
# separadas y muestra sus endpoints. Cada instancia tiene su propio
# data-dir (identidad, SQLite, logs y secretos) completamente aislado.
# ============================================================
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creando entorno virtual..."
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
}
$py = Join-Path $root ".venv\Scripts\python.exe"

$nodes = @(
    @{ Name = "MUR-01"; Port = 8101; Caps = "summarization" },
    @{ Name = "MUR-02"; Port = 8102; Caps = "translation" },
    @{ Name = "MUR-03"; Port = 8103; Caps = "review" }
)

foreach ($n in $nodes) {
    $dataDir = Join-Path $root ("data-node" + $n.Port)
    New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
    $nodeArgs = @(
        "-m", "mur_node",
        "--data-dir", $dataDir,
        "--host", "127.0.0.1",
        "--port", $n.Port,
        "--name", $n.Name,
        "--capabilities", $n.Caps
    )
    Start-Process -FilePath $py -ArgumentList $nodeArgs -WorkingDirectory $root
    Write-Host ("Nodo {0,-6} -> http://127.0.0.1:{1}  (datos: {2})" -f $n.Name, $n.Port, $dataDir)
    Start-Sleep -Milliseconds 400
}

Write-Host ""
Write-Host "Tokens de API: archivo api_token en cada data-dir (p. ej. data-node8101\api_token)."
Write-Host "Guía de la demo de tres MURs: docs\THREE_MUR_GUIDE.md"
Write-Host "Para detener: cierra las ventanas de cada nodo (o Administrador de tareas -> python)."