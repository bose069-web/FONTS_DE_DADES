"""Token de Supabase Auth → usuario de cat.usuario con sus roles."""
from functools import lru_cache
from typing import Iterator

import jwt
from fastapi import Depends, Header

from .config import config
from .db import Ctx, transaccion
from .errores import ErrorApi


@lru_cache
def _jwks() -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{config().supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json")


def verificar_token(token: str) -> str:
    c = config()
    try:
        if c.supabase_jwt_secret:
            datos = jwt.decode(token, c.supabase_jwt_secret, algorithms=["HS256"], audience=c.jwt_audience)
        else:
            clave = _jwks().get_signing_key_from_jwt(token).key
            datos = jwt.decode(token, clave, algorithms=["RS256", "ES256"], audience=c.jwt_audience)
    except jwt.PyJWTError:
        raise ErrorApi("NO_AUTENTICADO")
    sub = datos.get("sub")
    if not sub:
        raise ErrorApi("NO_AUTENTICADO")
    return sub


def _token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ErrorApi("NO_AUTENTICADO")
    return verificar_token(authorization.split(" ", 1)[1].strip())


def ctx(usuario_id: str = Depends(_token)) -> Iterator[Ctx]:
    with transaccion(usuario_id) as c:
        u = c.uno(
            """select u.id::text, u.nombre, u.email::text, u.departamento_id, u.activo, u.idioma::text,
                      d.nombre as departamento
               from usuario u left join departamento d on d.id = u.departamento_id
               where u.id = %s""",
            (usuario_id,),
        )
        if not u or not u["activo"]:
            raise ErrorApi("SIN_PERMISO")
        c.usuario = u
        c.roles = {r["rol"] for r in c.todos("select rol::text from usuario_rol where usuario_id = %s", (usuario_id,))}
        yield c


def requiere(c: Ctx, *roles: str):
    if not c.roles:
        raise ErrorApi("SIN_ROLES")
    if roles and not (c.roles & set(roles)):
        raise ErrorApi("SIN_PERMISO")
