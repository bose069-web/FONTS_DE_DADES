param(
    [switch]$DeNou
)

$ErrorActionPreference = "Stop"
$projectRoot = $PSScriptRoot
$backend = Join-Path $projectRoot "backend"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"

Push-Location $projectRoot
try {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker no está instalado o no está disponible en PATH. Instala e inicia Docker Desktop."
    }

    Write-Host "Iniciando PostgreSQL con pgvector..."
    & docker compose up -d bd
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo iniciar PostgreSQL. Comprueba que Docker Desktop esté abierto."
    }

    $databaseReady = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        & docker compose exec -T bd pg_isready -U postgres -d postgres *> $null
        if ($LASTEXITCODE -eq 0) {
            $databaseReady = $true
            break
        }
        Start-Sleep -Seconds 2
    }
    if (-not $databaseReady) {
        throw "PostgreSQL no ha respondido después de 60 segundos."
    }

    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pythonCommand) {
        throw "No encuentro Python. Instala Python 3.12 o posterior y vuelve a intentarlo."
    }
    & python -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "Se necesita Python 3.12 o posterior."
    }

    if (-not (Test-Path $venvPython)) {
        Write-Host "Creando el entorno virtual del backend..."
        & python -m venv (Join-Path $backend ".venv")
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo crear el entorno virtual de Python."
        }
    }

    & $venvPython -c "import fastapi, uvicorn, psycopg, pydantic_settings, jwt, fdd_datos"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Instalando dependencias del backend (y el paquete fdd_datos de Izan)..."
        # Desde backend/: requirements.txt instala ../etl con una ruta relativa
        Push-Location $backend
        & $venvPython -m pip install -r "requirements.txt"
        Pop-Location
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudieron instalar las dependencias del backend."
        }
    }

    $envFile = Join-Path $backend ".env"
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $backend ".env.dev") $envFile
        Write-Host "Configuración local creada en backend\.env."
    }

    & (Join-Path $backend "scripts\crear_bd.ps1") -DeNou:$DeNou
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo preparar la base de datos."
    }

    Write-Host "Abriendo la aplicación en http://localhost:8000 (API: http://localhost:8000/docs)."
    Write-Host "Para detener el servidor, pulsa Ctrl+C."
    Push-Location $backend
    try {
        & $venvPython -m uvicorn scripts.servidor_dev:app --reload --host 127.0.0.1 --port 8000
        if ($LASTEXITCODE -ne 0) {
            throw "El servidor terminó con un error."
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    Pop-Location
}
