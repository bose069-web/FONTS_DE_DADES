"""Los tests usan la base `fdd_test` (la crea db/initdb.sh) y la recrean al empezar."""

import os

import psycopg
import pytest

from fdd_datos import config, db, muestras, sinteticos

URL_TEST = os.environ.get("FDD_TEST_DATABASE_URL", "postgresql://fdd:fdd@localhost:5433/fdd_test")


@pytest.fixture(scope="session")
def url(tmp_path_factory):
    try:
        psycopg.connect(URL_TEST, connect_timeout=3).close()
    except psycopg.OperationalError as e:
        pytest.exit(f"No hay base de pruebas en {URL_TEST} (¿docker compose up -d?): {e}", 2)
    config.DIR_VAR = tmp_path_factory.mktemp("var")
    db.reiniciar(URL_TEST)
    with psycopg.connect(URL_TEST) as conn:
        sinteticos.generar(conn)
        muestras.generar(conn)
    return URL_TEST


@pytest.fixture
def conn(url):
    """Conexión dentro de una transacción que se deshace al acabar el test."""
    c = psycopg.connect(url)
    yield c
    c.rollback()
    c.close()


NURIA = "00000000-0000-4000-8000-000000000001"   # redactora (EXP)
CARLES = "00000000-0000-4000-8000-000000000002"  # revisor y redactor (DIR)
LAIA = "00000000-0000-4000-8000-000000000003"    # admin (SIS)
