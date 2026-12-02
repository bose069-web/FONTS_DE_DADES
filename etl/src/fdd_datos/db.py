"""Conexión y creación del esquema."""

from contextlib import contextmanager

import psycopg

from . import config


def conectar(url: str | None = None) -> psycopg.Connection:
    return psycopg.connect(url or config.DATABASE_URL)


@contextmanager
def transaccion(url: str | None = None, usuario_id: str | None = None):
    """Abre una conexión y una transacción. Con `usuario_id` la auditoría sabe quién actúa."""
    with conectar(url) as conn:
        with conn.transaction():
            if usuario_id:
                conn.execute("SELECT set_config('fdd.usuario_id', %s, true)", (usuario_id,))
            yield conn


def reiniciar(url: str | None = None, catalogos: bool = True) -> None:
    """Borra todo y vuelve a crear el esquema (y los catálogos). Solo para desarrollo y tests."""
    ficheros = sorted(config.DIR_ESQUEMA.glob("*.sql"))
    if catalogos:
        ficheros += sorted(config.DIR_CATALOGOS.glob("*.sql"))
    with conectar(url) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        for f in ficheros:
            conn.execute(f.read_text(encoding="utf-8"))
        conn.commit()
