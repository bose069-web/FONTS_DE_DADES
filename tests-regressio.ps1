# Tests de regressió de Font de Dades a Windows: backend (API + BD) i frontend (maqueta + api.js amb Playwright).
#
#   .\tests-regressio.ps1                 tot
#   .\tests-regressio.ps1 backend         només el backend
#   .\tests-regressio.ps1 frontend        només el frontend
#   .\tests-regressio.ps1 -Actualitza     quan un canvi és volgut: reescriu els snapshots
#
# Cal Docker Desktop amb el Postgres de docker-compose (docker compose up -d) i haver fet .\arrancar.ps1 un cop
# (crea backend\.venv amb les dependències). No cal psql: si no hi és, els tests carreguen l'SQL amb psycopg.
param([ValidateSet("tot", "backend", "frontend")][string]$Que = "tot", [switch]$Actualitza)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }
if ($Actualitza) { $env:ACTUALIZAR_SNAPSHOTS = "1" }

docker compose up -d bd | Out-Null

if ($Que -in "tot", "frontend") {
    & $py -c "import playwright, selenium" 2>$null
    if ($LASTEXITCODE -ne 0) { & $py -m pip install -q -r frontend\tests\requirements.txt }
    & $py -m playwright install chromium *> $null
    if ($LASTEXITCODE -ne 0) { Write-Host "· Sense Chromium de Playwright: es farà servir Chrome o Edge" }
}

$estat = 0
if ($Que -in "tot", "backend") {
    Write-Host "== Backend"
    Push-Location backend; & $py -m pytest -q; if ($LASTEXITCODE -ne 0) { $estat = 1 }; Pop-Location
}
if ($Que -in "tot", "frontend") {
    Write-Host "== Frontend"
    Push-Location frontend; & $py -m pytest -q; if ($LASTEXITCODE -ne 0) { $estat = 1 }; Pop-Location
}
if ($Actualitza) { Remove-Item Env:ACTUALIZAR_SNAPSHOTS }
exit $estat
