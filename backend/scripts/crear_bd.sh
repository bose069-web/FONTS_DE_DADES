#!/usr/bin/env bash
# Crea la base de dades local de desenvolupament (Postgres 15+ amb pgvector) en l'ordre del README de Bouba:
# esquema v1.0 d'Héctor → migracions → dades sintètiques. Després hi afegeix les dades de demo.
#
#   cd backend && bash scripts/crear_bd.sh
#
# Variables (opcionals): URL_ADMIN (per defecte postgres/postgres a localhost) i BD (per defecte fdd_dev).
# ATENCIÓ: esborra la base de dades BD si ja existeix.
set -euo pipefail
cd "$(dirname "$0")/.."

URL_ADMIN="${URL_ADMIN:-postgresql://postgres:postgres@localhost:5432/postgres}"
BD="${BD:-fdd_dev}"
URL="${URL_ADMIN%/*}/$BD"
export PGOPTIONS="--client-min-messages=warning"

echo "· Base de dades $BD"
psql "$URL_ADMIN" -v ON_ERROR_STOP=1 -q -c "drop database if exists $BD with (force)" -c "create database $BD"

for f in tests/sql/00_stub_supabase.sql tests/sql/10_esquema_v1_hector.sql supabase/migrations/*.sql supabase/seed.sql; do
  echo "  - $f"
  psql "$URL" -v ON_ERROR_STOP=1 -q -f "$f" > /dev/null
done

echo "· Dades de demo"
DATABASE_URL="$URL" python3 scripts/datos_demo.py
