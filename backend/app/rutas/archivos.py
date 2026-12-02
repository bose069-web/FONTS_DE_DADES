"""Carpeta vinculada y archivos. La clasificación con IA (OCR) es del ETL de Izan;
aquí solo se registran los archivos nuevos de la carpeta."""
import hashlib
import mimetypes
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import vectorizacion
from ..auth import ctx
from ..comun import ARCHIVO_SQL, archivo_json, archivo_o_404
from ..config import config
from ..db import Ctx
from ..errores import ErrorApi

r = APIRouter(tags=["Arxius"])
_TAREAS: dict[str, dict] = {}  # en memoria: la sincronización es síncrona y rápida


class CarpetaNueva(BaseModel):
    ruta: str = Field(min_length=1)


def _carpeta_json(cp: dict, n: int) -> dict:
    return {"id": cp["id"], "ruta": cp["ruta"], "ultima_sync": cp["ultima_sync"].isoformat() if cp["ultima_sync"] else None,
            "activa": cp["activa"], "num_archivos": n}


@r.get("/carpetas")
def listar_carpetas(c: Ctx = Depends(ctx, scope="function")):
    return [_carpeta_json(cp, c.uno("select count(*) as n from archivo where carpeta_id = %s", (cp["id"],))["n"])
            for cp in c.todos("select * from carpeta where usuario_id = %s order by ruta", (c.usuario_id,))]


@r.post("/carpetas", status_code=201)
def crear_carpeta(body: CarpetaNueva, c: Ctx = Depends(ctx, scope="function")):
    ruta = "/" + body.ruta.strip().strip("/")
    if ".." in ruta.split("/"):
        raise ErrorApi("VALIDACION", {"ruta": "Ruta no vàlida."})
    cp = c.uno("select * from carpeta where usuario_id = %s and ruta = %s", (c.usuario_id, ruta)) or \
        c.uno("insert into carpeta (usuario_id, ruta) values (%s, %s) returning *", (c.usuario_id, ruta))
    return _carpeta_json(cp, 0)


@r.post("/carpetas/{carpeta_id}/sincronizar", status_code=202)
def sincronizar(carpeta_id: int, c: Ctx = Depends(ctx, scope="function")):
    cp = c.uno("select * from carpeta where id = %s and usuario_id = %s", (carpeta_id, c.usuario_id))
    if not cp:
        raise ErrorApi("NO_ENCONTRADO")
    base = (config().almacen_dir / cp["ruta"].lstrip("/")).resolve()
    nuevos = 0
    if base.is_dir():
        for f in sorted(p for p in base.rglob("*") if p.is_file()):
            ruta = cp["ruta"] + "/" + f.relative_to(base).as_posix()
            if c.uno("select 1 from archivo where carpeta_id = %s and ruta = %s", (carpeta_id, ruta)):
                continue
            datos = f.read_bytes()
            c.ejecutar("""insert into archivo (carpeta_id, nombre_archivo, ruta, hash, mime, tamano_bytes)
                          values (%s, %s, %s, %s, %s, %s)""",
                       (carpeta_id, f.name, ruta, hashlib.sha256(datos).hexdigest(), mimetypes.guess_type(f.name)[0], len(datos)))
            nuevos += 1
    c.ejecutar("update carpeta set ultima_sync = now() where id = %s", (carpeta_id,))
    tarea = {"id": str(uuid.uuid4()), "estado": "completada", "progreso": 1,
             "resultado": {"nuevos": nuevos, "clasificados": 0, "requieren_revision": 0}, "error": None}
    _TAREAS[tarea["id"]] = tarea
    return tarea


@r.get("/tareas/{tarea_id}")
def obtener_tarea(tarea_id: str, c: Ctx = Depends(ctx, scope="function")):
    if tarea_id not in _TAREAS:
        raise ErrorApi("NO_ENCONTRADO")
    return _TAREAS[tarea_id]


@r.get("/archivos")
def listar_archivos(estado: str | None = None, lote_id: int | None = None, c: Ctx = Depends(ctx, scope="function")):
    filas = c.todos(ARCHIVO_SQL + " where (%s::bigint is null or l.id = %s) order by a.creado_en desc", (lote_id, lote_id))
    out = [archivo_json(f) for f in filas]
    return [a for a in out if estado is None or a["estado"] == estado]


@r.get("/archivos/{archivo_id}")
def obtener_archivo(archivo_id: int, c: Ctx = Depends(ctx, scope="function")):
    a = archivo_o_404(c, archivo_id)
    out = archivo_json(a)
    out["ruta"] = a["ruta"]
    out["tamano_bytes"] = a["tamano_bytes"]
    out["extraido"] = a.get("ocr_json") or {}
    return out


# ---- Departament suggerit (vectorización) ----------------------------------

class Decision(BaseModel):
    departamento_id: int | None = None


class Reproceso(BaseModel):
    archivos_ids: list[int] = []
    recalcular_perfiles: bool = True


@r.get("/archivos/{archivo_id}/departamento-propuesto", tags=["Departament suggerit"])
def obtener_departamento(archivo_id: int, c: Ctx = Depends(ctx, scope="function")):
    return vectorizacion.obtener(c, archivo_id)


@r.post("/archivos/{archivo_id}/departamento-propuesto/confirmar", tags=["Departament suggerit"])
def confirmar_departamento(archivo_id: int, body: Decision | None = None, c: Ctx = Depends(ctx, scope="function")):
    archivo_o_404(c, archivo_id)
    return vectorizacion.decidir(c, archivo_id, body.departamento_id if body else None)


@r.post("/archivos/{archivo_id}/departamento-propuesto/deshacer", tags=["Departament suggerit"])
def deshacer_departamento(archivo_id: int, c: Ctx = Depends(ctx, scope="function")):
    archivo_o_404(c, archivo_id)
    return vectorizacion.deshacer(c, archivo_id)


@r.get("/lotes/{lote_id}/departamentos-propuestos", tags=["Departament suggerit"])
def departamentos_lote(lote_id: int, c: Ctx = Depends(ctx, scope="function")):
    if not c.uno("select 1 from lote_revision where id = %s", (lote_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    ids = [x["archivo_id"] for x in c.todos(
        """select i.archivo_id from incluye i where i.lote_id = %s and i.decision = 'aprobado'
           and not exists (select 1 from envio_archivo ea where ea.lote_id = i.lote_id and ea.archivo_id = i.archivo_id)
           order by i.archivo_id""", (lote_id,))]
    out = []
    for a in ids:
        try:
            out.append(vectorizacion.obtener(c, a))
        except ErrorApi as e:
            if e.codigo != "SIN_VECTORIZAR":
                raise
    return out


@r.post("/vectorizacion/reprocesar", status_code=202, tags=["Departament suggerit"])
def reprocesar(body: Reproceso | None = None, c: Ctx = Depends(ctx, scope="function")):
    from ..auth import requiere
    requiere(c, "admin")
    body = body or Reproceso()
    res = vectorizacion.reprocesar(c, body.archivos_ids, body.recalcular_perfiles)
    tarea = {"id": str(uuid.uuid4()), "estado": "completada", "progreso": 1, "resultado": res, "error": None}
    _TAREAS[tarea["id"]] = tarea
    return tarea
