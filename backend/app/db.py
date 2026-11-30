"""Conexión a Postgres. Cada petición va en una transacción con RLS activo.

La API se conecta como `postgres` y, al empezar la petición, se pone en el papel
del usuario (`set local role authenticated` + `request.jwt.claim.sub`). Así se
aplican las políticas de Héctor. Para lo que solo hace el sistema (auditoría,
propuestas de departamento, mensajes automáticos) se usa `with ctx.sistema():`,
dentro de la misma transacción.
"""
from contextlib import contextmanager
from typing import Any

from psycopg import pq
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import config

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(config().database_url, min_size=1, max_size=10, open=True,
                               kwargs={"row_factory": dict_row, "autocommit": False})
    return _pool


def cerrar_pool():
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


class Ctx:
    """Transacción de una petición, ya con el usuario puesto."""

    def __init__(self, conn, usuario_id: str):
        self.conn = conn
        self.usuario_id = usuario_id
        self.roles: set[str] = set()
        self.usuario: dict = {}

    def entrar_como_usuario(self):
        self.conn.execute("set local search_path = cat, public")
        self.conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (self.usuario_id,))
        self.conn.execute("set local role authenticated")

    @contextmanager
    def sistema(self):
        self._nivel = getattr(self, "_nivel", 0) + 1
        if self._nivel == 1:
            self.conn.execute("reset role")
        try:
            yield self
        finally:
            self._nivel -= 1
            if self._nivel == 0 and self.conn.info.transaction_status != pq.TransactionStatus.INERROR:
                self.conn.execute("set local role authenticated")

    def uno(self, sql: str, params: Any = None) -> dict | None:
        return self.conn.execute(sql, params).fetchone()

    def todos(self, sql: str, params: Any = None) -> list[dict]:
        return self.conn.execute(sql, params).fetchall()

    def ejecutar(self, sql: str, params: Any = None):
        return self.conn.execute(sql, params)

    def auditar(self, entidad: str, entidad_id, accion: str, datos: dict | None = None):
        with self.sistema():
            self.conn.execute(
                "insert into auditoria (actor_id, entidad, entidad_id, accion, datos) values (%s, %s, %s, %s, %s)",
                (self.usuario_id, entidad, str(entidad_id), accion, Jsonb(datos) if datos is not None else None),
            )


@contextmanager
def transaccion(usuario_id: str):
    with pool().connection() as conn:
        with conn.transaction():
            ctx = Ctx(conn, usuario_id)
            ctx.entrar_como_usuario()
            yield ctx
