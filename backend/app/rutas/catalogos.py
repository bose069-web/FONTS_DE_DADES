"""Sesión (/yo), catálogos, plantillas, usuarios (admin), filtros guardados y actividad."""
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, EmailStr, Field

from ..auth import ctx, requiere
from ..comun import actividad_json, j, usuario_breve
from ..config import config
from ..db import Ctx
from ..errores import ErrorApi
from ..rutas_disco import normalizar_carpeta

r = APIRouter()
Rol = Literal["redactor", "revisor", "admin"]


def _usuario_json(c: Ctx, u: dict) -> dict:
    with c.sistema():
        roles = sorted(x["rol"] for x in c.todos("select rol::text from usuario_rol where usuario_id = %s", (u["id"],)))
        acceso = c.uno("select last_sign_in_at from auth.users where id = %s", (u["id"],))
    return {
        "id": str(u["id"]), "nombre": u["nombre"], "email": u["email"], "departamento_id": u["departamento_id"],
        "roles": roles, "idioma": u["idioma"], "tema": u["tema"], "preferencias": u["preferencias"],
        "ruta_archivador": u["ruta_archivador"], "activo": u["activo"],
        "ultimo_acceso": acceso["last_sign_in_at"].isoformat() if acceso and acceso["last_sign_in_at"] else None,
    }


_U = "select id, nombre, email::text as email, departamento_id, idioma::text as idioma, tema::text as tema, preferencias, ruta_archivador, activo from usuario"


# ---- Sesión -----------------------------------------------------------------

class Preferencias(BaseModel):
    idioma: Literal["ca", "es"] | None = None
    tema: Literal["claro", "oscuro", "sistema"] | None = None
    preferencias: dict | None = None
    ruta_archivador: str | None = None


@r.get("/yo", tags=["Sessió"])
def obtener_yo(c: Ctx = Depends(ctx, scope="function")):
    return _usuario_json(c, c.uno(_U + " where id = %s", (c.usuario_id,)))


@r.patch("/yo", tags=["Sessió"])
def actualizar_yo(body: Preferencias, c: Ctx = Depends(ctx, scope="function")):
    cambios = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "ruta_archivador" in cambios:
        cambios["ruta_archivador"] = normalizar_carpeta(cambios["ruta_archivador"], "ruta_archivador")
    with c.sistema():  # la política de usuario solo deja escribir al admin; cada uno cambia lo suyo aquí
        for k, v in cambios.items():
            c.ejecutar(f"update usuario set {k} = %s where id = %s", (j(v) if k == "preferencias" else v, c.usuario_id))
    return _usuario_json(c, c.uno(_U + " where id = %s", (c.usuario_id,)))


# ---- Catálogos --------------------------------------------------------------

@r.get("/departamentos", tags=["Catàlegs"])
def departamentos(c: Ctx = Depends(ctx, scope="function")):
    return c.todos("select id, codigo, nombre from departamento order by nombre")


@r.get("/comarcas", tags=["Catàlegs"])
def comarcas(c: Ctx = Depends(ctx, scope="function")):
    return c.todos("select id, codigo, nombre from comarca order by nombre")


@r.get("/consorciados", tags=["Catàlegs"])
def consorciados(comarca_id: int | None = None, tipo: str | None = None, c: Ctx = Depends(ctx, scope="function")):
    return c.todos(
        """select id, nombre, tipo::text as tipo, comarca_id, poblacion, activo from consorciado
           where (%s::smallint is null or comarca_id = %s) and (%s::text is null or tipo::text = %s) order by nombre""",
        (comarca_id, comarca_id, tipo, tipo))


@r.get("/puntos-entrega", tags=["Catàlegs"])
def puntos(consorciado_id: int | None = None, c: Ctx = Depends(ctx, scope="function")):
    return c.todos("""select id, consorciado_id, nombre, deposito, activo from punto_entrega
                      where (%s::bigint is null or consorciado_id = %s) order by nombre""", (consorciado_id, consorciado_id))


def _plantilla_json(c: Ctx, p: dict) -> dict:
    dest = c.todos("""select d.id, d.nombre, d.tipo::text as tipo, d.email::text as email, d.activo from plantilla_destinatario pd
                      join destinatario d on d.id = pd.destinatario_id where pd.plantilla_id = %s order by d.nombre""", (p["id"],))
    return {"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "periodicidad": p["periodicidad"],
            "departamento_id": p["departamento_id"], "departamento": p["departamento"],
            "estado": "activa" if p["activa"] else "inactiva",
            "secciones": p["secciones"], "destinatarios": dest, "tipo": "dades" if p["codigo"] == "subministrament" else "text"}


_P = "select p.*, d.nombre as departamento from plantilla_informe p join departamento d on d.id = p.departamento_id"


@r.get("/plantillas", tags=["Catàlegs"])
def plantillas(c: Ctx = Depends(ctx, scope="function")):
    return [_plantilla_json(c, p) for p in c.todos(_P + " order by p.nombre")]


@r.get("/plantillas/{plantilla_id}", tags=["Catàlegs"])
def plantilla(plantilla_id: int, c: Ctx = Depends(ctx, scope="function")):
    p = c.uno(_P + " where p.id = %s", (plantilla_id,))
    if not p:
        raise ErrorApi("NO_ENCONTRADO")
    return _plantilla_json(c, p)


class PlantillaCambios(BaseModel):
    nombre: str | None = Field(default=None, min_length=1)
    estado: Literal["activa", "inactiva"] | None = None
    destinatarios_ids: list[int] | None = None


@r.patch("/plantillas/{plantilla_id}", tags=["Catàlegs"])
def actualizar_plantilla(plantilla_id: int, body: PlantillaCambios, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "admin")
    if not c.uno("select 1 from plantilla_informe where id = %s", (plantilla_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    if body.nombre:
        c.ejecutar("update plantilla_informe set nombre = %s where id = %s", (body.nombre, plantilla_id))
    if body.estado:
        c.ejecutar("update plantilla_informe set activa = %s where id = %s", (body.estado == "activa", plantilla_id))
    if body.destinatarios_ids is not None:
        c.ejecutar("delete from plantilla_destinatario where plantilla_id = %s", (plantilla_id,))
        for d in set(body.destinatarios_ids):
            c.ejecutar("insert into plantilla_destinatario (plantilla_id, destinatario_id) values (%s, %s)", (plantilla_id, d))
    c.auditar("plantilla", plantilla_id, "plantilla_actualizada", body.model_dump(exclude_unset=True))
    return plantilla(plantilla_id, c)


# ---- Usuarios (admin) -------------------------------------------------------

@r.get("/usuarios", tags=["Administració"])
def listar_usuarios(rol: Rol | None = None, c: Ctx = Depends(ctx, scope="function")):
    """El admin ve la ficha completa. El resto ve nombre y roles de los activos (para elegir revisor)."""
    with c.sistema():
        filas = c.todos(_U + """ u where (%s::text is null or exists (select 1 from usuario_rol r
                                  where r.usuario_id = u.id and r.rol::text = %s)) order by nombre""", (rol, rol))
    if "admin" in c.roles:
        return [_usuario_json(c, u) for u in filas]
    out = []
    for u in filas:
        if u["activo"]:
            b = usuario_breve(c, u["id"])
            with c.sistema():
                b["roles"] = sorted(x["rol"] for x in c.todos("select rol::text from usuario_rol where usuario_id = %s", (u["id"],)))
            out.append(b)
    return out


class UsuarioCambios(BaseModel):
    nombre: str | None = Field(default=None, min_length=1)
    departamento_id: int | None = None
    roles: list[Rol] | None = None
    activo: bool | None = None


@r.patch("/usuarios/{usuario_id}", tags=["Administració"])
def actualizar_usuario(usuario_id: str, body: UsuarioCambios, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "admin")
    if not c.uno("select 1 from usuario where id::text = %s", (usuario_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    if body.roles is not None and not body.roles:
        raise ErrorApi("SIN_ROLES", status=422)
    # Que nadie se quede fuera: ni el admin se quita a sí mismo el acceso, ni se queda el equipo sin admin
    # (Schemathesis como admin desactivó a Laia y ya nadie podía administrar).
    pierde_admin = body.activo is False or (body.roles is not None and "admin" not in body.roles)
    if pierde_admin:
        if usuario_id == c.usuario_id:
            raise ErrorApi("VALIDACION", {"roles": "No et pots treure l'accés d'administració a tu mateix."}, status=409)
        with c.sistema():
            otros = c.uno("""select count(*) as n from usuario_rol r join usuario u on u.id = r.usuario_id
                             where r.rol = 'admin' and u.activo and u.id::text <> %s""", (usuario_id,))["n"]
        if otros == 0:
            raise ErrorApi("VALIDACION", {"roles": "Ha de quedar almenys una persona amb accés d'administració."}, status=409)
    # No se quita el rol a quien tiene lotes en marcha con ese rol (el lote se quedaría sin redactora o revisor)
    if body.roles is not None or body.activo is False:
        nuevos = set(body.roles) if body.roles is not None else set()
        with c.sistema():
            for rol, col in (("redactor", "redactor_id"), ("revisor", "revisor_id")):
                if (body.activo is False or rol not in nuevos) and c.uno(
                        f"select 1 from lote_revision where {col}::text = %s and estado in ('abierto', 'en_revision') limit 1",
                        (usuario_id,)):
                    raise ErrorApi("VALIDACION", {"roles": f"Té lots en revisió com a {rol}. Tanca'ls o anul·la'ls abans."},
                                   status=409)
    for k in ("nombre", "departamento_id", "activo"):
        v = getattr(body, k)
        if v is not None:
            c.ejecutar(f"update usuario set {k} = %s where id::text = %s", (v, usuario_id))
    if body.roles is not None:
        c.ejecutar("delete from usuario_rol where usuario_id::text = %s", (usuario_id,))
        for rol in set(body.roles):
            c.ejecutar("insert into usuario_rol (usuario_id, rol) values (%s::uuid, %s)", (usuario_id, rol))
    c.auditar("usuario", usuario_id, "usuario_actualizado", body.model_dump(exclude_unset=True))
    return _usuario_json(c, c.uno(_U + " where id::text = %s", (usuario_id,)))


class UsuarioNuevo(BaseModel):
    nombre: str = Field(min_length=1)
    email: EmailStr
    departamento_id: int | None = None
    roles: list[Rol] = Field(min_length=1)


@r.post("/usuarios", status_code=201, tags=["Administració"])
def invitar_usuario(body: UsuarioNuevo, c: Ctx = Depends(ctx, scope="function")):
    """Invita por Supabase Auth; el trigger B3 crea cat.usuario y aquí se ponen roles y departamento."""
    requiere(c, "admin")
    cfg = config()
    if not (cfg.supabase_url and cfg.supabase_service_role_key):
        raise ErrorApi("VALIDACION", detalle="Falta SUPABASE_URL o SUPABASE_SERVICE_ROLE_KEY a l'.env", status=503)
    with c.sistema():
        if c.uno("select 1 from usuario where email = %s", (body.email,)):
            raise ErrorApi("EMAIL_REPETIDO")
    dep = c.uno("select codigo from departamento where id = %s", (body.departamento_id,)) if body.departamento_id else None
    resp = httpx.post(f"{cfg.supabase_url.rstrip('/')}/auth/v1/invite", timeout=20,
                      headers={"apikey": cfg.supabase_service_role_key, "Authorization": f"Bearer {cfg.supabase_service_role_key}"},
                      json={"email": body.email, "data": {"nombre": body.nombre, "departamento": dep["codigo"] if dep else None}})
    if resp.status_code >= 400:
        raise ErrorApi("VALIDACION", detalle=f"Supabase: {resp.text[:200]}", status=502)
    uid = resp.json()["id"]
    for rol in set(body.roles):
        c.ejecutar("insert into usuario_rol (usuario_id, rol) values (%s, %s) on conflict do nothing", (uid, rol))
    c.auditar("usuario", uid, "usuario_invitado", {"email": body.email, "roles": body.roles})
    return _usuario_json(c, c.uno(_U + " where id = %s", (uid,)))


# ---- Filtros guardados ------------------------------------------------------

class FiltroNuevo(BaseModel):
    nombre: str = Field(min_length=1)
    plantilla_id: int | None = None
    criterios: dict = {}


@r.get("/filtros", tags=["Arxius"])
def listar_filtros(c: Ctx = Depends(ctx, scope="function")):
    return c.todos("select id, nombre, plantilla_id, criterios, creado_en from filtro_guardado where usuario_id = %s order by nombre",
                   (c.usuario_id,))


@r.post("/filtros", status_code=201, tags=["Arxius"])
def crear_filtro(body: FiltroNuevo, c: Ctx = Depends(ctx, scope="function")):
    if c.uno("select 1 from filtro_guardado where usuario_id = %s and nombre = %s", (c.usuario_id, body.nombre)):
        raise ErrorApi("VALIDACION", {"nombre": "Ja tens un filtre amb aquest nom."}, status=409)
    return c.uno("""insert into filtro_guardado (usuario_id, plantilla_id, nombre, criterios) values (%s, %s, %s, %s)
                    returning id, nombre, plantilla_id, criterios, creado_en""",
                 (c.usuario_id, body.plantilla_id, body.nombre, j(body.criterios)))


@r.delete("/filtros/{filtro_id}", status_code=204, tags=["Arxius"])
def borrar_filtro(filtro_id: int, c: Ctx = Depends(ctx, scope="function")):
    if c.ejecutar("delete from filtro_guardado where id = %s and usuario_id = %s", (filtro_id, c.usuario_id)).rowcount == 0:
        raise ErrorApi("NO_ENCONTRADO")
    return Response(status_code=204)


# ---- Actividad --------------------------------------------------------------

@r.get("/actividad", tags=["Tauler"])
def actividad(limite: int = 50, c: Ctx = Depends(ctx, scope="function")):
    """La propia; el admin ve la de todo el equipo (políticas de auditoría de Héctor)."""
    filas = c.todos("select * from auditoria order by creado_en desc limit %s", (min(max(limite, 1), 200),))
    return [actividad_json(c, a) for a in filas]
