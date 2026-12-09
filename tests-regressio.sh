#!/usr/bin/env bash
# Tests de regressió de Font de Dades: backend (API + BD) i frontend (maqueta + api.js amb Playwright).
#
#   bash tests-regressio.sh                 tot
#   bash tests-regressio.sh backend         només el backend (tests de Bouba + regressió)
#   bash tests-regressio.sh frontend        només el frontend
#   ACTUALIZAR_SNAPSHOTS=1 bash tests-regressio.sh   quan un canvi és volgut: reescriu els snapshots
#
# Cal el Postgres amb pgvector de docker-compose (docker compose up -d) i les dependències del backend.
set -euo pipefail
cd "$(dirname "$0")"
QUE="${1:-tot}"
PY="${PYTHON:-python3}"

if [[ "$QUE" == "tot" || "$QUE" == "frontend" ]]; then
  "$PY" -c "import playwright, selenium" 2>/dev/null || "$PY" -m pip install -q -r frontend/tests/requirements.txt
  "$PY" -m playwright install chromium >/dev/null 2>&1 || echo "· Sense Chromium de Playwright: es farà servir Chrome o Edge"
fi

estat=0
if [[ "$QUE" == "tot" || "$QUE" == "backend" ]]; then
  echo "== Backend"
  (cd backend && "$PY" -m pytest -q) || estat=1
fi
if [[ "$QUE" == "tot" || "$QUE" == "frontend" ]]; then
  echo "== Frontend"
  (cd frontend && "$PY" -m pytest -q) || estat=1
fi
exit $estat
