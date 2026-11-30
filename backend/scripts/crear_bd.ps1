param(
    [switch]$DeNou
)

$ErrorActionPreference = "Stop"
$backend = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$projectRoot = (Resolve-Path (Join-Path $backend "..")).Path
$databaseName = "fdd_dev"

Push-Location $projectRoot
try {
    $existing = & docker compose exec -T bd psql -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$databaseName'"
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo comprobar la base de datos. ¿Está iniciado Docker Desktop?"
    }
    $exists = ([string]$existing).Trim() -eq "1"

    if ($exists -and -not $DeNou) {
        Write-Host "La base de datos $databaseName ya existe; se conservan sus datos."
        return
    }

    Write-Host "Preparando la base de datos $databaseName..."
    if ($exists) {
        & docker compose exec -T bd psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q -c "DROP DATABASE $databaseName WITH (FORCE)"
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo borrar la base de datos anterior."
        }
    }
    & docker compose exec -T bd psql -U postgres -d postgres -v ON_ERROR_STOP=1 -q -c "CREATE DATABASE $databaseName"
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo crear la base de datos."
    }

    $sqlFiles = @(
        (Join-Path $backend "tests\sql\00_stub_supabase.sql"),
        (Join-Path $backend "tests\sql\10_esquema_v1_hector.sql")
    )
    $sqlFiles += Get-ChildItem (Join-Path $backend "supabase\migrations") -Filter "*.sql" |
        Sort-Object Name |
        ForEach-Object { $_.FullName }
    $sqlFiles += Join-Path $backend "supabase\seed.sql"

    foreach ($sqlFile in $sqlFiles) {
        Write-Host "  - $([System.IO.Path]::GetFileName($sqlFile))"
        & docker compose cp $sqlFile "bd:/tmp/fdd-init.sql"
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo copiar el archivo SQL $sqlFile al contenedor."
        }
        & docker compose exec -T bd psql -U postgres -d $databaseName -v ON_ERROR_STOP=1 -q -f /tmp/fdd-init.sql
        if ($LASTEXITCODE -ne 0) {
            throw "Falló la ejecución de $sqlFile."
        }
    }

    Write-Host "Añadiendo datos sintéticos de demostración..."
    Push-Location $backend
    try {
        & (Join-Path $backend ".venv\Scripts\python.exe") scripts\datos_demo.py
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudieron cargar los datos de demostración."
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    Pop-Location
}
