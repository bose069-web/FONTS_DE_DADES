#!/bin/sh
# El entrypoint de postgres no entra en subcarpetas: aplica aquí el esquema y los
# catálogos en orden. También crea la base de los tests (fdd_test), vacía.
set -e
for f in /docker-entrypoint-initdb.d/1-schema/*.sql /docker-entrypoint-initdb.d/2-seed/*.sql; do
    echo "aplicando $f"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$f"
done
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -c "CREATE DATABASE ${POSTGRES_DB}_test"
