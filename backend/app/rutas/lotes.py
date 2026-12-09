"""B5 · Lotes de revisión, decisiones, envíos y destinatarios.

Reglas de 03 §3:
 2. Un archivo que ya está en un lote no se puede volver a seleccionar.
 3. Retornar exige comentario (y le llega a la redactora por Missatgeria).
 4. Archivo enviado = candado: la decisión ya no cambia.
 5. Solo salen los aprobados que aún no se han enviado; al menos un archivo y un destinatario.
 7. No se borra un destinatario que ya ha recibido envíos.
"""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, EmailStr, Field

from .. import vectorizacion
from ..auth import ctx, requiere
from ..comun import archivos, avisar, estado_informes_de_archivos, usuario_breve
from ..config import config
from ..db import Ctx
from ..errores import ErrorApi

r = APIRouter()


class LoteNuevo(BaseModel):
    archivos_ids: list[int] = Field(min_length=1)
    revisor_id: str
    mensaje: str | None = None
    fecha_limite: date | None = None


class DecisionNueva(BaseModel):
    decision: Literal["aprobado", "retornado"]
    comentario: str | None = None


class EnvioNuevo(BaseModel):
    lote_id: int
    archivos_ids: list[int] = []
    destinatarios_ids: list[int] = []
    canal: Literal["email"] = "email"


TiposDest = Literal["direccion", "junta", "asamblea", "sanidad", "aca", "consorciado", "otro"]


class DestinatarioNuevo(BaseModel):
    nombre: str = Field(min_length=1)
    tipo: TiposDest
    email: EmailStr


class DestinatarioCambios(BaseModel):
    nombre: str | None = Field(default=None, min_length=1)
    tipo: TiposDest | None = None
    email: EmailStr | None = None
    activo: bool | None = None


# ---- Lotes ------------------------------------------------------------------

def _lote_row(c: Ctx, lote_id: int) -> dict:
    l = c.uno("select * from lote_revision where id = %s", (lote_id,))
    if not l:
        raise ErrorApi("NO_ENCONTRADO")
    return l


def _items(c: Ctx, lote_id: int) -> list[dict]:
    return c.todos(
        """select i.*, exists (select 1 from envio_archivo ea where ea.lote_id = i.lote_id and ea.archivo_id = i.archivo_id) as enviado
           from incluye i where i.lote_id = %s order by i.archivo_id""", (lote_id,))


def _resumen_lote(c: Ctx, l: dict, items: list[dict] | None = None) -> dict:
    items = items if items is not None else _items(c, l["id"])
    cuenta = lambda d: sum(1 for i in items if i["decision"] == d)
    return {
        "id": l["id"], "codigo": l["codigo"], "estado": l["estado"],
        "redactor": usuario_breve(c, l["redactor_id"]), "revisor": usuario_breve(c, l["revisor_id"]),
        "fecha_limite": l["fecha_limite"].isoformat() if l["fecha_limite"] else None,
        "creado_en": l["creado_en"].isoformat(),
        "progreso": {"aprobados": cuenta("aprobado"), "retornados": cuenta("retornado"),
                     "pendientes": cuenta("pendiente"), "enviados": sum(1 for i in items if i["enviado"])},
    }


def _lote_json(c: Ctx, l: dict) -> dict:
    items = _items(c, l["id"])
    arch = {a["id"]: a for a in archivos(c, [i["archivo_id"] for i in items])}
    out = _resumen_lote(c, l, items)
    out["mensaje"] = l["mensaje"]
    out["items"] = [{
        "archivo": arch.get(i["archivo_id"]), "decision": i["decision"], "comentario": i["comentario"],
        "decidido_por": usuario_breve(c, i["decidido_por"]),
        "decidido_en": i["decidido_en"].isoformat() if i["decidido_en"] else None,
        "anadido_en": l["creado_en"].isoformat(), "enviado": i["enviado"],
    } for i in items]
    out["puede_decidir"] = str(l["revisor_id"]) == c.usuario_id and l["estado"] in ("abierto", "en_revision")
    out["enviables"] = sum(1 for i in items if i["decision"] == "aprobado" and not i["enviado"])
    return out


def _codigo(c: Ctx, tabla: str, letra: str) -> str:
    anio = datetime.now().year
    with c.sistema():
        c.ejecutar("select pg_advisory_xact_lock(hashtext(%s))", (tabla,))
        n = c.uno(f"select count(*) as n from {tabla} where codigo like %s", (f"{letra}-{anio}-%",))["n"]
        if tabla == "envio":
            n = c.uno("select count(distinct codigo) as n from envio where codigo like %s", (f"{letra}-{anio}-%",))["n"]
    return f"{letra}-{anio}-{n + 1:03d}"


@r.get("/lotes", tags=["Lots"])
def listar_lotes(estado: str | None = None, c: Ctx = Depends(ctx, scope="function")):
    filas = c.todos("select * from lote_revision where (%s::text is null or estado::text = %s) order by creado_en desc",
                    (estado, estado))
    return [_resumen_lote(c, l) for l in filas]


@r.post("/lotes", status_code=201, tags=["Lots"])
def crear_lote(body: LoteNuevo, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "redactor")
    if body.revisor_id == c.usuario_id:
        raise ErrorApi("REVISOR_ES_REDACTOR")
    with c.sistema():
        es_rev = c.uno("select exists (select 1 from usuario_rol r join usuario u on u.id = r.usuario_id "
                       "where r.usuario_id::text = %s and r.rol = 'revisor' and u.activo) as ok", (body.revisor_id,))["ok"]
    if not es_rev:
        raise ErrorApi("REVISOR_SIN_ROL")
    ids = sorted(set(body.archivos_ids))
    propios = {x["id"] for x in c.todos(
        "select a.id from archivo a join carpeta cp on cp.id = a.carpeta_id where a.id = any(%s) and cp.usuario_id = %s",
        (ids, c.usuario_id))}
    if set(ids) - propios:
        raise ErrorApi("NO_ENCONTRADO", detalle=f"Arxius: {sorted(set(ids) - propios)}")
    with c.sistema():
        ocupados = c.todos("""select i.archivo_id from incluye i join lote_revision l on l.id = i.lote_id
                              where i.archivo_id = any(%s) and l.estado <> 'anulado'
                                and i.decision <> 'retornado'""", (ids,))
    if ocupados:
        raise ErrorApi("ARCHIVO_EN_OTRO_LOTE", detalle=f"Arxius: {[o['archivo_id'] for o in ocupados]}")

    l = c.uno("""insert into lote_revision (codigo, redactor_id, revisor_id, estado, mensaje, fecha_limite)
                 values (%s, %s, %s, 'en_revision', %s, %s) returning *""",
              (_codigo(c, "lote_revision", "L"), c.usuario_id, body.revisor_id, body.mensaje, body.fecha_limite))
    for a in ids:
        c.ejecutar("insert into incluye (lote_id, archivo_id) values (%s, %s)", (l["id"], a))
    estado_informes_de_archivos(c, ids, "en_revision")
    avisar(c, body.revisor_id, f"Nou lot {l['codigo']} per revisar",
           body.mensaje or f"{c.usuario['nombre']} t'ha enviat {len(ids)} arxius per revisar.", lote_id=l["id"])
    c.auditar("lote", l["id"], "lote_creado", {"archivos": ids, "revisor": body.revisor_id})
    return _lote_json(c, _lote_row(c, l["id"]))


@r.get("/lotes/{lote_id}", tags=["Lots"])
def obtener_lote(lote_id: int, c: Ctx = Depends(ctx, scope="function")):
    return _lote_json(c, _lote_row(c, lote_id))


@r.post("/lotes/{lote_id}/anular", tags=["Lots"])
def anular_lote(lote_id: int, c: Ctx = Depends(ctx, scope="function")):
    l = _lote_row(c, lote_id)
    if str(l["redactor_id"]) != c.usuario_id and "admin" not in c.roles:
        raise ErrorApi("SIN_PERMISO")
    items = _items(c, lote_id)
    if any(i["decision"] != "pendiente" for i in items):
        raise ErrorApi("LOTE_CON_DECISIONES")
    c.ejecutar("update lote_revision set estado = 'anulado', cerrado_en = now() where id = %s", (lote_id,))
    estado_informes_de_archivos(c, [i["archivo_id"] for i in items], "generado")
    c.auditar("lote", lote_id, "lote_anulado")
    return _lote_json(c, _lote_row(c, lote_id))


@r.put("/lotes/{lote_id}/archivos/{archivo_id}/decision", tags=["Lots"])
def decidir_archivo(lote_id: int, archivo_id: int, body: DecisionNueva, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "revisor")
    l = _lote_row(c, lote_id)
    if str(l["revisor_id"]) != c.usuario_id:
        raise ErrorApi("SIN_PERMISO")
    item = next((i for i in _items(c, lote_id) if i["archivo_id"] == archivo_id), None)
    if not item:
        raise ErrorApi("NO_ENCONTRADO")
    # Primero el candado del archivo enviado (contrato: DECISION_BLOQUEADA), también con el lote ya cerrado
    if item["enviado"]:
        raise ErrorApi("DECISION_BLOQUEADA")
    if l["estado"] not in ("abierto", "en_revision"):
        raise ErrorApi("VALIDACION", detalle="El lot ja no està en revisió.", status=409)
    comentario = (body.comentario or "").strip() or None
    if body.decision == "retornado" and not comentario:
        raise ErrorApi("COMENTARIO_OBLIGATORIO", {"comentario": "Escriu un comentari per poder retornar l'arxiu."})
    c.ejecutar("""update incluye set decision = %s, comentario = %s, decidido_por = %s
                  where lote_id = %s and archivo_id = %s""",
               (body.decision, comentario, c.usuario_id, lote_id, archivo_id))
    estado_informes_de_archivos(c, [archivo_id], body.decision)
    if body.decision == "retornado":
        nombre = c.uno("select nombre_archivo from archivo where id = %s", (archivo_id,))["nombre_archivo"]
        avisar(c, str(l["redactor_id"]), f"{l['codigo']} · {nombre} retornat", comentario, lote_id=lote_id)
    c.auditar("lote", lote_id, f"archivo_{body.decision}", {"archivo": archivo_id, "comentario": comentario})
    return _lote_json(c, _lote_row(c, lote_id))


@r.get("/lotes/{lote_id}/envio-preparado", tags=["Enviaments"])
def preparar_envio(lote_id: int, c: Ctx = Depends(ctx, scope="function")):
    _lote_row(c, lote_id)
    ids = [i["archivo_id"] for i in _items(c, lote_id) if i["decision"] == "aprobado" and not i["enviado"]]
    deps = []
    for a in ids:
        try:
            deps.append(vectorizacion.obtener(c, a))
        except ErrorApi as e:
            if e.codigo != "SIN_VECTORIZAR":
                raise
            deps.append({"archivo_id": a, "estado": "propuesto", "propuesta": None, "alternativa": None,
                         "opciones": [], "margen": None, "margen_minimo": config().margen_minimo,
                         "confianza_baja": True, "departamento_final": None,
                         "puede_decidir": vectorizacion.puede_decidir(c, a)})
    sugeridos = c.todos(
        """select distinct d.* from exportacion e join version_informe v on v.id = e.version_id
           join informe i on i.id = v.informe_id join plantilla_destinatario pd on pd.plantilla_id = i.plantilla_id
           join destinatario d on d.id = pd.destinatario_id where e.archivo_id = any(%s) and d.activo order by d.nombre""",
        (ids,))
    return {"lote_id": lote_id, "archivos": archivos(c, ids), "departamentos": deps,
            "destinatarios_sugeridos": [_dest_json(d) for d in sugeridos]}


# ---- Envíos -----------------------------------------------------------------

def _envio_json(c: Ctx, codigo: str) -> dict:
    filas = c.todos("select * from envio where codigo = %s order by id", (codigo,))
    if not filas:
        raise ErrorApi("NO_ENCONTRADO")
    f0 = filas[0]
    lote = c.uno("select id, codigo from lote_revision where id = %s", (f0["lote_id"],))
    ids = [x["archivo_id"] for x in c.todos("select distinct archivo_id from envio_archivo where envio_id = %s", (f0["id"],))]
    dests = {d["id"]: d for d in c.todos("select * from destinatario where id = any(%s)", ([f["destinatario_id"] for f in filas],))}
    return {
        "id": f0["id"], "codigo": codigo, "lote": lote, "fecha": f0["fecha"].isoformat(),
        "creado_por": usuario_breve(c, f0["creado_por"]), "archivos": archivos(c, ids),
        "destinatarios": [{"destinatario": _dest_json(dests[f["destinatario_id"]]), "estado": f["estado"],
                           "enviado_en": f["enviado_en"].isoformat() if f["enviado_en"] else None, "error": f["error"]}
                          for f in filas],
    }


@r.get("/envios", tags=["Enviaments"])
def listar_envios(lote_id: int | None = None, c: Ctx = Depends(ctx, scope="function")):
    codigos = c.todos("""select codigo, min(fecha) as f from envio where codigo is not null
                         and (%s::bigint is null or lote_id = %s) group by codigo order by f desc""", (lote_id, lote_id))
    return [_envio_json(c, x["codigo"]) for x in codigos]


@r.get("/envios/{envio_id}", tags=["Enviaments"])
def obtener_envio(envio_id: int, c: Ctx = Depends(ctx, scope="function")):
    e = c.uno("select codigo from envio where id = %s", (envio_id,))
    if not e:
        raise ErrorApi("NO_ENCONTRADO")
    return _envio_json(c, e["codigo"])


@r.post("/envios", status_code=201, tags=["Enviaments"])
def crear_envio(body: EnvioNuevo, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "redactor", "admin")
    l = _lote_row(c, body.lote_id)
    if str(l["redactor_id"]) != c.usuario_id and "admin" not in c.roles:
        raise ErrorApi("SIN_PERMISO")
    archivos_ids, dest_ids = sorted(set(body.archivos_ids)), sorted(set(body.destinatarios_ids))
    if not archivos_ids or not dest_ids:
        raise ErrorApi("ENVIO_VACIO")
    items = {i["archivo_id"]: i for i in _items(c, body.lote_id)}
    malos = [a for a in archivos_ids if a not in items or items[a]["decision"] != "aprobado" or items[a]["enviado"]]
    if malos:
        raise ErrorApi("ARCHIVO_NO_APROBADO", detalle=f"Arxius: {malos}")
    sin_dep = [a for a in archivos_ids if not vectorizacion.decidido(c, a)]
    if sin_dep:
        raise ErrorApi("DEPARTAMENTO_SIN_DECIDIR", detalle=f"Arxius: {sin_dep}")
    dests = c.todos("select id from destinatario where id = any(%s) and activo", (dest_ids,))
    if len(dests) != len(dest_ids):
        raise ErrorApi("VALIDACION", {"destinatarios_ids": "Algun destinatari no existeix o està desactivat."})

    codigo = _codigo(c, "envio", "E")
    simulado = config().envio_modo == "simulado"
    for d in dest_ids:
        # Sin RETURNING: la política de lectura de `envio` todavía no ve la fila dentro del mismo INSERT.
        c.ejecutar(
            """insert into envio (lote_id, destinatario_id, estado, canal, creado_por, codigo, enviado_en)
               values (%s, %s, %s, %s, %s, %s, %s)""",
            (body.lote_id, d, "enviado" if simulado else "preparado", body.canal, c.usuario_id, codigo,
             datetime.now().astimezone() if simulado else None))
        e = c.uno("select id from envio where codigo = %s and destinatario_id = %s", (codigo, d))
        for a in archivos_ids:
            c.ejecutar("insert into envio_archivo (envio_id, archivo_id, lote_id) values (%s, %s, %s)", (e["id"], a, body.lote_id))
    estado_informes_de_archivos(c, archivos_ids, "enviado")

    restantes = _items(c, body.lote_id)
    if all(i["decision"] != "pendiente" for i in restantes) and all(i["enviado"] for i in restantes if i["decision"] == "aprobado"):
        c.ejecutar("update lote_revision set estado = 'cerrado', cerrado_en = now() where id = %s", (body.lote_id,))
    c.auditar("envio", codigo, "envio_creado", {"lote": body.lote_id, "archivos": archivos_ids, "destinatarios": dest_ids,
                                                "modo": config().envio_modo})
    return _envio_json(c, codigo)


# ---- Destinatarios (admin) --------------------------------------------------

def _dest_json(d: dict, num: int | None = None) -> dict:
    out = {"id": d["id"], "nombre": d["nombre"], "tipo": d["tipo"], "email": d["email"], "activo": d["activo"]}
    if num is not None:
        out["num_envios"] = num
    return out


def _num_envios(c: Ctx, dest_id: int) -> int:
    with c.sistema():
        return c.uno("select count(*) as n from envio where destinatario_id = %s", (dest_id,))["n"]


@r.get("/destinatarios", tags=["Destinataris"])
def listar_destinatarios(c: Ctx = Depends(ctx, scope="function")):
    return [_dest_json(d, _num_envios(c, d["id"])) for d in c.todos("select * from destinatario order by nombre")]


def _email_libre(c: Ctx, email: str, excepto: int | None = None):
    if c.uno("select 1 from destinatario where lower(email::text) = lower(%s) and id is distinct from %s", (email, excepto)):
        raise ErrorApi("EMAIL_REPETIDO")


@r.post("/destinatarios", status_code=201, tags=["Destinataris"])
def crear_destinatario(body: DestinatarioNuevo, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "admin")
    _email_libre(c, body.email)
    d = c.uno("insert into destinatario (nombre, tipo, email) values (%s, %s, %s) returning *", (body.nombre.strip(), body.tipo, body.email))
    c.auditar("destinatario", d["id"], "destinatario_creado")
    return _dest_json(d, 0)


@r.patch("/destinatarios/{dest_id}", tags=["Destinataris"])
def actualizar_destinatario(dest_id: int, body: DestinatarioCambios, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "admin")
    if not c.uno("select 1 from destinatario where id = %s", (dest_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    cambios = body.model_dump(exclude_unset=True)
    if cambios.get("email"):
        _email_libre(c, cambios["email"], dest_id)
    for k, v in cambios.items():
        if v is not None:
            c.ejecutar(f"update destinatario set {k} = %s where id = %s", (v, dest_id))
    c.auditar("destinatario", dest_id, "destinatario_actualizado", {k: str(v) for k, v in cambios.items()})
    return _dest_json(c.uno("select * from destinatario where id = %s", (dest_id,)), _num_envios(c, dest_id))


@r.delete("/destinatarios/{dest_id}", status_code=204, tags=["Destinataris"])
def borrar_destinatario(dest_id: int, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "admin")
    if not c.uno("select 1 from destinatario where id = %s", (dest_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    if _num_envios(c, dest_id):
        raise ErrorApi("DESTINATARIO_CON_ENVIOS")
    c.ejecutar("delete from plantilla_destinatario where destinatario_id = %s", (dest_id,))
    c.ejecutar("delete from destinatario where id = %s", (dest_id,))
    c.auditar("destinatario", dest_id, "destinatario_borrado")
    return Response(status_code=204)
