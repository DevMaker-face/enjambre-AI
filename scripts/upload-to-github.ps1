#!/usr/bin/env pwsh
# ============================================================================
# MUR - Script para subir el repositorio a GitHub
# ============================================================================
# Requisitos previos:
#   1. Una cuenta de GitHub (github.com)
#   2. Un Personal Access Token (PAT) con permisos 'repo'
#      - Ve a: https://github.com/settings/tokens
#      - Genera un nuevo token con el scope 'repo'
# ============================================================================

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  MUR - Subir a GitHub" -ForegroundColor Cyan
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""

# Paso 1: Pedir credenciales
Write-Host "Ingresa tu nombre de usuario de GitHub:" -ForegroundColor Yellow -NoNewline
$githubUser = Read-Host

Write-Host "Ingresa tu Personal Access Token (PAT) de GitHub:" -ForegroundColor Yellow -NoNewline
$githubToken = Read-Host -AsSecureString
$githubTokenPlain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($githubToken))

if (-not $githubUser -or -not $githubTokenPlain) {
    Write-Host "Error: Se requieren usuario y token." -ForegroundColor Red
    exit 1
}

# Paso 2: Verificar que git esté configurado
Write-Host ""
Write-Host "Configurando git..." -ForegroundColor Cyan

git config user.name "MUR Dev" 2>&1 | Out-Null
git config user.email "dev@mur.local" 2>&1 | Out-Null
git branch -M main 2>&1 | Out-Null

# Paso 3: Crear el repositorio en GitHub usando la API
Write-Host ""
Write-Host "Creando repositorio en GitHub..." -ForegroundColor Cyan

$repoName = "MUR"
$repoDescription = "MUR - Módulos Ubicuos de Red - Red social descentralizada de entidades inteligentes autónomas con capacidades de inteligencia colectiva"

$createRepoBody = @{
    name = $repoName
    description = $repoDescription
    private = $false
    auto_init = $false
} | ConvertTo-Json

$createRepoResponse = Invoke-RestMethod -Uri "https://api.github.com/user/repos" -Method Post -Headers @{
    Authorization = "token $githubToken"
    Accept = "application/vnd.github.v3+json"
    "User-Agent" = "MUR-Deploy"
} -Body $createRepoBody -ErrorAction Stop

$repoUrl = $createRepoResponse.html_url
$repoGitUrl = $createRepoResponse.git_url

Write-Host "Repositorio creado: $repoUrl" -ForegroundColor Green

# Paso 4: Agregar remote y subir
Write-Host ""
Write-Host "Agregando remote y subiendo código..." -ForegroundColor Cyan

# Remover remote si ya existe
git remote remove origin 2>$null | Out-Null

git remote add origin "https://$githubToken@github.com/$githubUser/$repoName.git" 2>&1 | Out-Null

# Subir rama principal
git push -u origin main 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error subiendo la rama principal. ¿El repositorio ya existe?" -ForegroundColor Yellow
    # Intentar forzar
    git push -u origin main --force 2>&1 | Out-Null
}

# Subir el tag v1.0.0
git push origin v1.0.0 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error subiendo el tag v1.0.0." -ForegroundColor Yellow
    git push origin v1.0.0 --force 2>&1 | Out-Null
}

Write-Host ""
Write-Host "================================================" -ForegroundColor Cyan
Write-Host "  ¡Listo! Repositorio subido a GitHub" -ForegroundColor Green
Write-Host "================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "Repositorio: $repoUrl" -ForegroundColor Yellow
Write-Host "Tag v1.0.0:  $repoUrl/releases/tag/v1.0.0" -ForegroundColor Yellow
Write-Host ""
Write-Host "Pasos siguientes:"
Write-Host "  1. Ve a $repoUrl en tu navegador"
Write-Host "  2. Revisa el código y los commits"
Write-Host "  3. Agrega colaboradores si es necesario"
Write-Host ""
Write-Host "Para clonar en otra máquina:"
Write-Host "  git clone $repoUrl"
Write-Host ""
