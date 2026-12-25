# Ejecuta la suite completa de pruebas de MUR (unit, integración, seguridad, e2e).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
.\.venv\Scripts\python.exe -m pytest -q
exit $LASTEXITCODE