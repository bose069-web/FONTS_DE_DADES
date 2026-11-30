"""Arrenca Font de Dades sense Docker: Postgres 18 + pgvector com a paquet Python.

Fa el mateix que `arrancar.ps1`, però la base de dades és `embedded-postgres`
(que porta els binaris de PostgreSQL i l'extensió `vector`), no un contenidor.

    cd backend
    ./.venv/Scripts/python.exe scripts/arrancar_sense_docker.py
    ./.venv/Scripts/python.exe scripts/arrancar_sense_docker.py --de-nou

Després: http://localhost:8000 (maqueta connectada) i /docs (API).
Aturar amb Ctrl+C; el Postgres també s'atura.
"""
import os
import subprocess
import sys
from pathlib import Path

try:
    import embedded_postgres as ep
    import psycopg
except ImportError:
    raise SystemExit("Falta embedded-postgres: ./.venv/Scripts/python.exe -m pip install embedded-postgres")

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
PGDATA = BACKEND / ".pgdata"
BD = "fdd_dev"
PSQL = Path(ep.__file__).parent / "pginstall" / "bin" / "psql.exe"
EXT_DIR = Path(ep.__file__).parent / "pginstall" / "share" / "extension"


def prepara_pgcrypto():
    """Aquest PostgreSQL no porta pgcrypto, pero nomes se'n fa servir gen_random_uuid(),
    que des de PostgreSQL 13 es al nucli. Deixem una extensio buida amb aquest nom."""
    if (EXT_DIR / "pgcrypto.control").exists():
        return
    (EXT_DIR / "pgcrypto.control").write_text(
        "comment = 'substitut local: gen_random_uuid() es al nucli'\ndefault_version = '1.3'\nrelocatable = true\n")
    (EXT_DIR / "pgcrypto--1.3.sql").write_text("-- buit: gen_random_uuid() es al nucli\n")
    print("· pgcrypto no ve amb aquest PostgreSQL; hi afegeixo un substitut buit")


def fitxers_sql():
    return [
        BACKEND / "tests" / "sql" / "00_stub_supabase.sql",
        BACKEND / "tests" / "sql" / "10_esquema_v1_hector.sql",
        *sorted((BACKEND / "supabase" / "migrations").glob("*.sql")),
        BACKEND / "supabase" / "seed.sql",
    ]


def psql(uri, *args):
    subprocess.run([str(PSQL), uri, "-v", "ON_ERROR_STOP=1", "-q", *args], check=True)


def existeix_bd(uri_admin):
    with psycopg.connect(uri_admin, autocommit=True) as cx:
        return cx.execute("select 1 from pg_database where datname = %s", (BD,)).fetchone() is not None


def te_esquema(uri_bd):
    try:
        with psycopg.connect(uri_bd, autocommit=True) as cx:
            return cx.execute(
                "select 1 from information_schema.tables where table_schema = 'cat' and table_name = 'departamento'"
            ).fetchone() is not None
    except psycopg.Error:
        return False


def main():
    de_nou = "--de-nou" in sys.argv
    if not PSQL.exists():
        raise SystemExit(f"No trobo psql a {PSQL}")
    prepara_pgcrypto()

    srv = ep.get_server(PGDATA)
    uri_admin = srv.get_uri()
    print(f"· Postgres local a {uri_admin}")

    if de_nou and existeix_bd(uri_admin):
        with psycopg.connect(uri_admin, autocommit=True) as cx:
            cx.execute(f'drop database if exists "{BD}" with (force)')

    if not existeix_bd(uri_admin):
        with psycopg.connect(uri_admin, autocommit=True) as cx:
            cx.execute(f'create database "{BD}"')
        print(f"· Base de dades {BD} creada")

    uri_bd = srv.get_uri(BD)
    if de_nou or not te_esquema(uri_bd):
        print("· Esquema, migracions i seed")
        for f in fitxers_sql():
            print(f"  - {f.relative_to(BACKEND)}")
            psql(uri_bd, "-f", str(f))
        print("· Dades de demo")
        subprocess.run([sys.executable, "scripts/datos_demo.py"], cwd=BACKEND, check=True,
                       env={**os.environ, "DATABASE_URL": uri_bd})
    else:
        print(f"· La base de dades {BD} ja existeix; es conserven les dades")

    os.environ["DATABASE_URL"] = uri_bd
    import uvicorn

    print("· Servidor a http://localhost:8000  (API: /docs · surt amb Ctrl+C)")
    uvicorn.run("scripts.servidor_dev:app", host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
