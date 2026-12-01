#!/usr/bin/env bash
# Arrenca Font de Dades en local: crea la base de dades la primera vegada (amb dades de demo)
# i obre el servidor de desenvolupament a http://localhost:8000 (maqueta connectada + API).
#
#   bash arrancar.sh            → arrenca (crea fdd_dev si no existeix)
#   bash arrancar.sh --de-nou   → esborra fdd_dev i la torna a crear
set -euo pipefail
cd "$(dirname "$0")/backend"

URL_ADMIN="${URL_ADMIN:-postgresql://postgres:postgres@localhost:5432/postgres}"
[ -f .env ] || { cp .env.dev .env; echo "· He creat backend/.env a partir de .env.dev"; }

python3 -c "import fastapi, uvicorn, psycopg, fdd_datos" 2>/dev/null || {
  echo "Falten les dependències del backend. Instal·la-les (millor en un entorn virtual):"
  echo "  cd backend && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
  exit 1; }
pg_isready -d "$URL_ADMIN" -q || {
  echo "No hi ha cap Postgres a $URL_ADMIN. Arrenca'l amb: docker compose up -d   (des de la carpeta font-de-dades)"
  exit 1; }

if [ "${1:-}" = "--de-nou" ] || ! psql "$URL_ADMIN" -Atc "select 1 from pg_database where datname = 'fdd_dev'" | grep -q 1; then
  bash scripts/crear_bd.sh
fi

echo "· Servidor a http://localhost:${PORT:-8000}  (API: /docs · surt amb Ctrl+C)"
exec uvicorn scripts.servidor_dev:app --reload --port "${PORT:-8000}"
