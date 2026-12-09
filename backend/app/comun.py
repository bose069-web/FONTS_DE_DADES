"""Consultas y formatos que comparten varias rutas."""
from psycopg.types.json import Jsonb

from .db import Ctx
from .errores import ErrorApi


def breve(row: dict | None, prefijo: str = "") -> dict | None:
    if not row or row.get(f"{prefijo}id") is None:
        return None
    return {"id": str(row[f"{prefijo}id"]), "nombre": row[f"{prefijo}nombre"], "departamento": row.get(f"{prefijo}departamento")}


def usuario_breve(ctx: Ctx, uid) -> dict | None:
    if uid is None:
        return None
    with ctx.sistema():
        r = ctx.uno("""select u.id::text as id, u.nombre, d.nombre as departamento
                       from usuario u left join departamento d on d.id = u.departamento_id where u.id = %s""", (uid,))
    return breve(r)


def actividad_json(ctx: Ctx, a: dict) -> dict:
    """Una fila de auditoría como `Actividad` del contrato. `usuario` y `fecha` se mantienen por la maqueta."""
    quien = usuario_breve(ctx, a["actor_id"])
    return {"id": a["id"], "actor": quien, "usuario": quien, "entidad": a["entidad"], "entidad_id": a["entidad_id"],
            "accion": a["accion"], "datos": a["datos"] or {}, "creado_en": a["creado_en"].isoformat(),
            "fecha": a["creado_en"].isoformat()}


# ---- Archivos ---------------------------------------------------------------

ARCHIVO_SQL = """
select a.id, a.nombre_archivo, a.mime, a.origen::text as origen, a.tipo, a.periodo, a.ruta,
       a.estado_clasificacion::text as clasificacion, a.requiere_revision, a.ocr_confianza, a.creado_en,
       a.tamano_bytes, a.departamento_id, a.ocr_json,
       co.id as comarca_id, co.codigo as comarca_codigo, co.nombre as comarca_nombre,
       l.id as lote_id, l.codigo as lote_codigo, i.decision::text as decision,
       exists (select 1 from envio_archivo ea where ea.archivo_id = a.id and ea.lote_id = l.id) as enviado,
       e.version_id as export_version_id
from archivo a
left join comarca co on co.id = a.comarca_id
left join lateral (
  select l.id, l.codigo, i.decision from incluye i join lote_revision l on l.id = i.lote_id
  where i.archivo_id = a.id and l.estado <> 'anulado' order by l.creado_en desc limit 1
) l on true
left join incluye i on i.lote_id = l.id and i.archivo_id = a.id
left join exportacion e on e.archivo_id = a.id
"""


def estado_archivo(r: dict) -> str:
    if r["clasificacion"] in ("pendiente", "sin_clasificar"):
        base = "sin_clasificar"
    elif r["clasificacion"] == "revisar":
        base = "revisar"
    else:
        base = "sin_lote"
    if r["lote_id"] is None:
        return base
    if r["enviado"]:
        return "enviado"
    return {"pendiente": "en_revision", "aprobado": "aprobado", "retornado": "retornado"}[r["decision"]]


def archivo_json(r: dict) -> dict:
    return {
        "id": r["id"],
        "nombre_archivo": r["nombre_archivo"],
        "mime": r["mime"],
        "origen": r["origen"],
        "tipo_documento": r["tipo"],
        "tematica": None,
        "periodo": r["periodo"].isoformat() if r["periodo"] else None,
        "comarca": {"id": r["comarca_id"], "codigo": r["comarca_codigo"], "nombre": r["comarca_nombre"]} if r["comarca_id"] else None,
        "consorciado": None,
        "estado": estado_archivo(r),
        "lote": {"id": r["lote_id"], "codigo": r["lote_codigo"]} if r["lote_id"] else None,
        "requiere_revision": r["requiere_revision"],
        "confianza": float(r["ocr_confianza"]) if r["ocr_confianza"] is not None else None,
        "creado_en": r["creado_en"].isoformat(),
    }


def archivos(ctx: Ctx, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    filas = ctx.todos(ARCHIVO_SQL + " where a.id = any(%s) order by a.id", (list(ids),))
    return [archivo_json(r) for r in filas]


def archivo_o_404(ctx: Ctx, archivo_id: int) -> dict:
    r = ctx.uno(ARCHIVO_SQL + " where a.id = %s", (archivo_id,))
    if not r:
        raise ErrorApi("NO_ENCONTRADO")
    return r


# ---- Informes: estado según lo que pasa con sus archivos exportados ----------

def estado_informes_de_archivos(ctx: Ctx, archivo_ids: list[int], estado: str):
    with ctx.sistema():
        ctx.ejecutar(
            """update informe set estado = %s::cat.estado_informe
               where id in (select v.informe_id from exportacion e join version_informe v on v.id = e.version_id
                            where e.archivo_id = any(%s))""",
            (estado, list(archivo_ids)),
        )


def avisar(ctx: Ctx, para: str, asunto: str, cuerpo: str, lote_id: int | None = None, informe_id: int | None = None):
    """Mensaje automático en Missatgeria (por ejemplo, el comentario al retornar)."""
    with ctx.sistema():
        m = ctx.uno(
            "insert into mensaje (remitente_id, informe_id, lote_id, asunto, cuerpo) values (%s, %s, %s, %s, %s) returning id",
            (ctx.usuario_id, informe_id, lote_id, asunto, cuerpo),
        )
        ctx.ejecutar("insert into mensaje_receptor (mensaje_id, usuario_id) values (%s, %s)", (m["id"], para))


def j(v):
    return Jsonb(v)
