"""Tests contra un Postgres de verdad (esquema de Héctor + migraciones + datos sintéticos).

Necesita un Postgres 15+ con pgvector en localhost (usuario postgres/postgres).
Cada test arranca con una base limpia copiada de una plantilla.
"""
import os
import shutil
import subprocess
import time
from pathlib import Path

import jwt
import psycopg
import pytest

RAIZ = Path(__file__).resolve().parent.parent
ADMIN_URL = os.environ.get("TEST_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
SECRETO = "secreto-de-tests-que-no-vale-para-nada-0123456789"

os.environ["DATABASE_URL"] = ADMIN_URL.rsplit("/", 1)[0] + "/fdd_test"
os.environ["SUPABASE_JWT_SECRET"] = SECRETO
os.environ["OLLAMA_URL"] = ""
os.environ["ENVIO_MODO"] = "simulado"
os.environ["EMBEDDINGS"] = "hashing"  # embeddings sin modelo (de Izan) para no depender de Ollama
os.environ["MARGEN_MINIMO"] = "0.02"

USUARIOS = {
    "nvalls": "00000000-0000-4000-8000-000000000001",
    "cmas": "00000000-0000-4000-8000-000000000002",
    "lsoler": "00000000-0000-4000-8000-000000000003",
    "jpuig": "00000000-0000-4000-8000-000000000004",
    "aroig": "00000000-0000-4000-8000-000000000005",
}

ARCHIVOS_SQL = [
    RAIZ / "tests/sql/00_stub_supabase.sql",
    *sorted((RAIZ / "supabase/migrations").glob("*.sql")),
    RAIZ / "supabase/seed.sql",
]


def _admin():
    return psycopg.connect(ADMIN_URL, autocommit=True)


@pytest.fixture(scope="session", autouse=True)
def plantilla_bd():
    with _admin() as c:
        c.execute("drop database if exists fdd_tpl with (force)")
        c.execute("create database fdd_tpl")
    url = ADMIN_URL.rsplit("/", 1)[0] + "/fdd_tpl"
    for f in ARCHIVOS_SQL:
        cargar_sql(url, f)
    yield


def cargar_sql(url: str, f: Path):
    """Ejecuta un .sql con psql; si no hay psql (Windows con Postgres en Docker), con psycopg."""
    if shutil.which("psql"):
        r = subprocess.run(["psql", url, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name}: {r.stderr}"
        return
    with psycopg.connect(url, autocommit=True) as c:
        try:
            c.execute(f.read_text(encoding="utf-8"))
        except psycopg.Error as e:
            raise AssertionError(f"{f.name}: {e}") from e


@pytest.fixture(autouse=True)
def bd(plantilla_bd, tmp_path, monkeypatch):
    from app import db
    from app.config import config

    db.cerrar_pool()
    with _admin() as c:
        c.execute("drop database if exists fdd_test with (force)")
        c.execute("create database fdd_test template fdd_tpl")
    config.cache_clear()
    monkeypatch.setenv("ALMACEN_DIR", str(tmp_path / "almacen"))
    yield
    db.cerrar_pool()
    config.cache_clear()


@pytest.fixture
def sql():
    """Consulta directa a la base de tests (como postgres, sin RLS)."""
    def q(texto, args=None):
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as c:
            cur = c.execute(texto, args)
            return cur.fetchall() if cur.description else None
    return q


def token(login: str) -> str:
    return jwt.encode({"sub": USUARIOS[login], "aud": "authenticated", "exp": int(time.time()) + 3600}, SECRETO, algorithm="HS256")


class Api:
    def __init__(self, client):
        self.c = client

    def como(self, login):
        h = {"Authorization": f"Bearer {token(login)}"}
        c = self.c

        class _U:
            def get(self, url, **kw): return c.get("/v1" + url, headers=h, **kw)
            def post(self, url, json=None, **kw): return c.post("/v1" + url, headers=h, json=json, **kw)
            def put(self, url, json=None, **kw): return c.put("/v1" + url, headers=h, json=json, **kw)
            def patch(self, url, json=None, **kw): return c.patch("/v1" + url, headers=h, json=json, **kw)
            def delete(self, url, **kw): return c.delete("/v1" + url, headers=h, **kw)
        return _U()


@pytest.fixture
def api():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        yield Api(client)


OCTUBRE = {"periodo_inicio": "2026-10-01", "periodo_fin": "2026-10-31"}


def plantilla(codigo: str) -> int:
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        return c.execute("select id from cat.plantilla_informe where codigo = %s", (codigo,)).fetchone()[0]


def sub() -> int:
    return plantilla("subministrament")


@pytest.fixture
def informe(api):
    """Informe de Subministrament d'octubre 2026 de Núria."""
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": dict(OCTUBRE)})
    assert r.status_code == 201, r.text
    return r.json()


def exportar(api, informe_id, formato="pdf"):
    r = api.como("nvalls").post(f"/informes/{informe_id}/exportaciones", {"formato": formato})
    assert r.status_code == 201, r.text
    return r.json()["archivo_id"]


@pytest.fixture
def lote(api, informe):
    """Lote L-AAAA-001 de Núria con 3 exportaciones, revisor Carles."""
    ids = [exportar(api, informe["id"], f) for f in ("pdf", "xlsx", "docx")]
    r = api.como("nvalls").post("/lotes", {"archivos_ids": ids, "revisor_id": USUARIOS["cmas"], "mensaje": "Per revisar"})
    assert r.status_code == 201, r.text
    return {"id": r.json()["id"], "archivos": ids, "informe_id": informe["id"]}
