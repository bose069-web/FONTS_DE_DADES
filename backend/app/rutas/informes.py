"""B4 · Informes: generar (F1–F2), filtrar y agrupar (F3–F4), cambios (F5),
resumen (F6), versiones y deshacer (F7), exportar (F8)."""
import hashlib
from urllib.parse import quote
from datetime import date
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from pydantic import BaseModel, Field

from .. import calculo, vectorizacion
from ..auth import ctx, requiere
from ..comun import actividad_json, j, usuario_breve
from ..config import config
from ..db import Ctx
from ..errores import ErrorApi
from ..exportar import MIME, exportar
from ..interprete import interpretar
from ..resumen import resumir
from ..rutas_disco import en_almacen, en_almacen_o_error, normalizar_carpeta

r = APIRouter(tags=["Informes"])


class Filtros(BaseModel):
    comarcas_ids: list[int] = []
    tipo_consorciado: Literal["municipio", "industria"] | None = None
    punto_entrega_id: int | None = None


class PeriodoComparado(BaseModel):
    inicio: date
    fin: date


class Parametros(BaseModel):
    periodo_inicio: date
    periodo_fin: date
    periodo_comparado: PeriodoComparado | None = None
    filtros: Filtros = Filtros()
    agrupacion: Literal["comarca", "tipo_consorciado", "punto_entrega", "mes"] = "comarca"
    mostrar: dict[str, bool] = {}


class InformeNuevo(BaseModel):
    plantilla_id: int
    archivo_datos_id: int | None = None
    parametros: Parametros


class ParametrosCambio(BaseModel):
    periodo_inicio: date | None = None
    periodo_fin: date | None = None
    filtros: Filtros | None = None
    agrupacion: Literal["comarca", "tipo_consorciado", "punto_entrega", "mes"] | None = None
    mostrar: dict[str, bool] | None = None


class CambioNuevo(BaseModel):
    peticion: str | None = Field(default=None, min_length=1)
    parametros: ParametrosCambio | None = None


class ExportacionNueva(BaseModel):
    formato: Literal["pdf", "xlsx", "docx"]
    version_numero: int | None = None
    carpeta_id: int | None = None


# ---------------------------------------------------------------------------

def _dump(p: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in p.items()}


def _plantilla(c: Ctx, plantilla_id: int) -> dict:
    p = c.uno("""select p.id, p.codigo, p.nombre, p.periodicidad, p.activa, p.departamento_id, p.secciones,
                        d.nombre as departamento
                 from plantilla_informe p join departamento d on d.id = p.departamento_id where p.id = %s""", (plantilla_id,))
    if not p:
        raise ErrorApi("NO_ENCONTRADO")
    return p


def _plantilla_json(p: dict) -> dict:
    return {"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "periodicidad": p["periodicidad"],
            "departamento_id": p["departamento_id"], "departamento": p["departamento"],
            "estado": "activa" if p["activa"] else "inactiva", "secciones": p["secciones"] or [],
            "tipo": "dades", "tipo_informe": "dades" if p["codigo"] == "subministrament" else "text"}


def _informe_row(c: Ctx, informe_id: int) -> dict:
    i = c.uno("select * from informe where id = %s", (informe_id,))
    if not i:
        raise ErrorApi("NO_ENCONTRADO")
    return i


def _version_row(c: Ctx, informe_id: int, numero: int | None = None) -> dict:
    if numero is None:
        v = c.uno("select * from version_informe where informe_id = %s order by numero desc limit 1", (informe_id,))
    else:
        v = c.uno("select * from version_informe where informe_id = %s and numero = %s", (informe_id, numero))
    if not v:
        raise ErrorApi("NO_ENCONTRADO")
    return v


def _version_json(c: Ctx, v: dict) -> dict:
    return {
        "id": v["id"], "numero": v["numero"], "parametros": v["parametros"], "tabla": v["tabla"],
        "resumen": v["resumen"], "resumen_referencias": v["resumen_referencias"],
        "resumen_generado_por": v["resumen_generado_por"], "secciones": [], "punts_clau": [],
        "creado_por": usuario_breve(c, v["creado_por"]), "creado_en": v["creado_en"].isoformat(),
    }


def _pendiente(c: Ctx, informe_id: int) -> dict | None:
    return c.uno("select * from cambio where informe_id = %s and estado = 'propuesto'", (informe_id,))


def _resumen_informe(c: Ctx, i: dict) -> dict:
    v = _version_row(c, i["id"])
    p = _plantilla(c, i["plantilla_id"])
    return {
        "id": i["id"], "titulo": calculo.titulo(p["nombre"], v["parametros"]), "plantilla": _plantilla_json(p),
        "autor": usuario_breve(c, i["autor_id"]), "estado": i["estado"], "version_actual": v["numero"],
        "tiene_cambio_pendiente": _pendiente(c, i["id"]) is not None, "actualizado_en": i["actualizado_en"].isoformat(),
    }


def _informe_json(c: Ctx, i: dict, avisos: list | None = None) -> dict:
    out = _resumen_informe(c, i)
    out["version"] = _version_json(c, _version_row(c, i["id"]))
    cp = _pendiente(c, i["id"])
    out["cambio_pendiente"] = _cambio_json(c, cp) if cp else None
    lote = c.uno("""select l.id, l.codigo from exportacion e join version_informe v on v.id = e.version_id
                    join incluye inc on inc.archivo_id = e.archivo_id join lote_revision l on l.id = inc.lote_id
                    where v.informe_id = %s and l.estado <> 'anulado' order by l.creado_en desc limit 1""", (i["id"],))
    out["lote"] = lote
    out["avisos"] = avisos or []
    out["seguimiento"] = [actividad_json(c, a) for a in c.todos(
        "select * from auditoria where entidad = 'informe' and entidad_id = %s order by creado_en", (str(i["id"]),))]
    return out


def _calcular(c: Ctx, parametros: dict) -> tuple[dict, list, dict, dict]:
    p, avisos = calculo.normalizar(parametros)
    tabla = calculo.calcular_tabla(c, p)
    res = resumir(tabla, p) if p["mostrar"].get("resumen", True) else {"resumen": None, "resumen_referencias": [], "resumen_generado_por": None}
    return p, avisos, tabla, res


def _nueva_version(c: Ctx, informe_id: int, p: dict, tabla: dict, res: dict) -> dict:
    v = c.uno(
        """insert into version_informe (informe_id, filtros, agrupacion, tabla, resumen, resumen_generado_por,
                                        creado_por, parametros, resumen_referencias)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning *""",
        (informe_id, j(p["filtros"]), p["agrupacion"], j(tabla), res["resumen"], res["resumen_generado_por"],
         c.usuario_id, j(p), j(res["resumen_referencias"])),
    )
    c.ejecutar("update informe set periodo_inicio = %s, periodo_fin = %s where id = %s",
               (p["periodo_inicio"], p["periodo_fin"], informe_id))
    return v


def _solo_autor(c: Ctx, i: dict):
    requiere(c, "redactor")
    if str(i["autor_id"]) != c.usuario_id:
        raise ErrorApi("SIN_PERMISO")


# ---- Informes ---------------------------------------------------------------

@r.get("/informes")
def listar_informes(estado: str | None = None, c: Ctx = Depends(ctx, scope="function")):
    filas = c.todos("select * from informe where (%s::text is null or estado::text = %s) order by actualizado_en desc",
                    (estado, estado))
    return [_resumen_informe(c, i) for i in filas]


@r.post("/informes", status_code=201)
def crear_informe(body: InformeNuevo, c: Ctx = Depends(ctx, scope="function")):
    requiere(c, "redactor")
    pl = _plantilla(c, body.plantilla_id)
    if pl["codigo"] != "subministrament":
        raise ErrorApi("VALIDACION", {"plantilla_id": "De moment només es pot generar «Subministrament mensual»."})
    if body.archivo_datos_id is not None:
        raise ErrorApi("VALIDACION", {"archivo_datos_id": "Encara no es poden fer servir arxius CSV/Excel: es fan servir les dades del CAT."})
    p, avisos, tabla, res = _calcular(c, _dump(body.parametros.model_dump(mode="json")))
    i = c.uno("""insert into informe (plantilla_id, autor_id, periodo_inicio, periodo_fin)
                 values (%s, %s, %s, %s) returning *""", (pl["id"], c.usuario_id, p["periodo_inicio"], p["periodo_fin"]))
    _nueva_version(c, i["id"], p, tabla, res)
    c.auditar("informe", i["id"], "informe_creado", {"version": 1})
    return _informe_json(c, _informe_row(c, i["id"]), avisos)


@r.get("/informes/{informe_id}")
def obtener_informe(informe_id: int, c: Ctx = Depends(ctx, scope="function")):
    return _informe_json(c, _informe_row(c, informe_id))


@r.get("/informes/{informe_id}/versiones")
def listar_versiones(informe_id: int, c: Ctx = Depends(ctx, scope="function")):
    _informe_row(c, informe_id)
    filas = c.todos("select * from version_informe where informe_id = %s order by numero desc", (informe_id,))
    actual = filas[0]["numero"] if filas else None
    peticiones = {x["version_resultado_id"]: x["peticion"] for x in c.todos(
        "select version_resultado_id, peticion from cambio where informe_id = %s and version_resultado_id is not null", (informe_id,))}
    recuperadas = {(x["datos"] or {}).get("nueva"): (x["datos"] or {}).get("desde") for x in c.todos(
        "select datos from auditoria where entidad = 'informe' and entidad_id = %s and accion = 'version_recuperada'", (str(informe_id),))}

    def descripcion(v):
        if v["id"] in peticiones:
            return peticiones[v["id"]]
        if v["numero"] in recuperadas:
            return f"Recuperada de la versió {recuperadas[v['numero']]}"
        return "Informe generat" if v["numero"] == 1 else f"Versió {v['numero']}"

    return [{"numero": v["numero"], "descripcion": descripcion(v), "parametros": v["parametros"],
             "creado_por": usuario_breve(c, v["creado_por"]), "creado_en": v["creado_en"].isoformat(),
             "actual": v["numero"] == actual, "es_actual": v["numero"] == actual,
             "total_m3": v["tabla"].get("total", {}).get("valores", {}).get("volumen_m3")} for v in filas]


@r.get("/informes/{informe_id}/versiones/{numero}")
def obtener_version(informe_id: int, numero: int, c: Ctx = Depends(ctx, scope="function")):
    _informe_row(c, informe_id)
    return _version_json(c, _version_row(c, informe_id, numero))


@r.post("/informes/{informe_id}/versiones/{numero}/recuperar", status_code=201)
def recuperar_version(informe_id: int, numero: int, c: Ctx = Depends(ctx, scope="function")):
    """F7 · Recuperar (y deshacer = recuperar la anterior) crea una versión NUEVA; no borra nada."""
    i = _informe_row(c, informe_id)
    _solo_autor(c, i)
    if _pendiente(c, informe_id):
        raise ErrorApi("CAMBIO_PENDIENTE")
    vieja = _version_row(c, informe_id, numero)
    actual = _version_row(c, informe_id)
    if vieja["numero"] == actual["numero"]:
        raise ErrorApi("VALIDACION", {"numero": "Ja és la versió actual."})
    # Se copian tabla y resumen tal cual: la versión conserva sus cifras (regla 3).
    nueva = _nueva_version(c, informe_id, vieja["parametros"], vieja["tabla"],
                           {"resumen": vieja["resumen"], "resumen_generado_por": vieja["resumen_generado_por"],
                            "resumen_referencias": vieja["resumen_referencias"]})
    c.auditar("informe", informe_id, "version_recuperada", {"desde": numero, "nueva": nueva["numero"]})
    return _version_json(c, nueva)


# ---- Cambios (F5) -----------------------------------------------------------

def _cambio_json(c: Ctx, cb: dict) -> dict:
    vo = c.uno("select numero, tabla from version_informe where id = %s", (cb["version_origen_id"],))
    vr = c.uno("select numero from version_informe where id = %s", (cb["version_resultado_id"],)) if cb["version_resultado_id"] else None
    out = {
        "id": cb["id"], "estado": cb["estado"], "tipo": cb["tipo"], "peticion": cb["peticion"],
        "interpretacion": cb["interpretacion"], "parametros_propuestos": cb["parametros_propuestos"],
        "version_origen": vo["numero"], "version_resultado": vr["numero"] if vr else None,
        "usuario": usuario_breve(c, cb["usuario_id"]), "creado_en": cb["creado_en"].isoformat(),
        "resuelto_en": cb["resuelto_en"].isoformat() if cb["resuelto_en"] else None,
    }
    if cb["estado"] == "propuesto":
        p, _, tabla, res = _calcular(c, cb["parametros_propuestos"])
        out["vista_previa"] = {"tabla": tabla, "resumen": res["resumen"], "diferencias": calculo.diferencias(vo["tabla"], tabla)}
    return out


def _ultimo_mes_con_datos(c: Ctx) -> date:
    return c.uno("select max(periodo) as m from suministro")["m"]


@r.get("/informes/{informe_id}/cambios")
def listar_cambios(informe_id: int, c: Ctx = Depends(ctx, scope="function")):
    _informe_row(c, informe_id)
    return [_cambio_json(c, cb) for cb in c.todos("select * from cambio where informe_id = %s order by id desc", (informe_id,))]


@r.post("/informes/{informe_id}/cambios", status_code=201)
def proponer_cambio(informe_id: int, body: CambioNuevo, c: Ctx = Depends(ctx, scope="function")):
    i = _informe_row(c, informe_id)
    _solo_autor(c, i)
    if not body.peticion and not body.parametros:
        raise ErrorApi("VALIDACION", {"peticion": "Escriu la petició o canvia algun control."})
    if _pendiente(c, informe_id):
        raise ErrorApi("CAMBIO_PENDIENTE")
    actual = _version_row(c, informe_id)
    nuevos = dict(actual["parametros"])
    frases, tipo = [], "filtro"
    if body.parametros:
        cambios = {k: v for k, v in body.parametros.model_dump(mode="json", exclude_unset=True).items() if v is not None}
        nuevos.update(cambios)
        frases += [f"Canvi de {k}" for k in cambios]
        tipo = "agrupacion" if set(cambios) == {"agrupacion"} else ("texto" if set(cambios) == {"mostrar"} else "filtro")
    if body.peticion:
        comarcas = c.todos("select id, nombre from comarca order by id")
        nuevos, fr, tipo = interpretar(body.peticion, nuevos, comarcas, _ultimo_mes_con_datos(c))
        frases += fr
    p, _, tabla, _ = _calcular(c, nuevos)  # valida antes de guardar (p. ej. PERIODO_SIN_DATOS)
    cb = c.uno(
        """insert into cambio (informe_id, version_origen_id, usuario_id, peticion, tipo, parametros_propuestos, interpretacion)
           values (%s, %s, %s, %s, %s, %s, %s) returning *""",
        (informe_id, actual["id"], c.usuario_id, body.peticion or "Canvi amb els controls", tipo, j(p), j(frases)),
    )
    return _cambio_json(c, cb)


def _cambio_propuesto(c: Ctx, informe_id: int, cambio_id: int) -> dict:
    i = _informe_row(c, informe_id)
    _solo_autor(c, i)
    cb = c.uno("select * from cambio where id = %s and informe_id = %s", (cambio_id, informe_id))
    if not cb:
        raise ErrorApi("NO_ENCONTRADO")
    if cb["estado"] != "propuesto":
        raise ErrorApi("VALIDACION", detalle="El canvi ja està resolt.", status=409)
    return cb


@r.post("/informes/{informe_id}/cambios/{cambio_id}/confirmar")
def confirmar_cambio(informe_id: int, cambio_id: int, c: Ctx = Depends(ctx, scope="function")):
    cb = _cambio_propuesto(c, informe_id, cambio_id)
    p, _, tabla, res = _calcular(c, cb["parametros_propuestos"])
    v = _nueva_version(c, informe_id, p, tabla, res)
    c.ejecutar("update cambio set estado = 'confirmado', version_resultado_id = %s, resuelto_en = now() where id = %s",
               (v["id"], cambio_id))
    c.auditar("informe", informe_id, "cambio_confirmado", {"cambio": cambio_id, "version": v["numero"]})
    return _cambio_json(c, c.uno("select * from cambio where id = %s", (cambio_id,)))


@r.post("/informes/{informe_id}/cambios/{cambio_id}/descartar")
def descartar_cambio(informe_id: int, cambio_id: int, c: Ctx = Depends(ctx, scope="function")):
    _cambio_propuesto(c, informe_id, cambio_id)
    c.ejecutar("update cambio set estado = 'descartado', resuelto_en = now() where id = %s", (cambio_id,))
    return _cambio_json(c, c.uno("select * from cambio where id = %s", (cambio_id,)))


# ---- Exportar (F8) ----------------------------------------------------------

def _carpeta_destino(c: Ctx, carpeta_id: int | None) -> dict:
    if carpeta_id:
        cp = c.uno("select * from carpeta where id = %s and usuario_id = %s", (carpeta_id, c.usuario_id))
        if not cp:
            raise ErrorApi("NO_ENCONTRADO")
        return cp
    ruta = c.uno("select ruta_archivador from usuario where id = %s", (c.usuario_id,))["ruta_archivador"] or f"/arxiu/{c.usuario_id}"
    ruta = normalizar_carpeta(ruta, "ruta_archivador")
    cp = c.uno("select * from carpeta where usuario_id = %s and ruta = %s", (c.usuario_id, ruta))
    return cp or c.uno("insert into carpeta (usuario_id, ruta) values (%s, %s) returning *", (c.usuario_id, ruta))


def _exportacion_json(c: Ctx, e: dict) -> dict:
    return {"archivo_id": e["archivo_id"], "formato": e["formato"], "version_numero": e["numero"],
            "nombre_archivo": e["nombre_archivo"], "ruta": e["ruta"], "version_git": e["version_git"],
            "creado_por": usuario_breve(c, e["creado_por"]), "creado_en": e["creado_en"].isoformat()}


_EXP_SQL = """select e.*, v.numero, a.nombre_archivo, a.ruta from exportacion e
              join version_informe v on v.id = e.version_id join archivo a on a.id = e.archivo_id"""


@r.get("/informes/{informe_id}/exportaciones")
def listar_exportaciones(informe_id: int, c: Ctx = Depends(ctx, scope="function")):
    _informe_row(c, informe_id)
    return [_exportacion_json(c, e) for e in c.todos(_EXP_SQL + " where v.informe_id = %s order by e.creado_en desc", (informe_id,))]


@r.post("/informes/{informe_id}/exportaciones", status_code=201)
def exportar_informe(informe_id: int, body: ExportacionNueva, tareas: BackgroundTasks, c: Ctx = Depends(ctx, scope="function")):
    i = _informe_row(c, informe_id)
    _solo_autor(c, i)
    v = _version_row(c, informe_id, body.version_numero)
    pl = _plantilla(c, i["plantilla_id"])
    titulo = calculo.titulo(pl["nombre"], v["parametros"])
    datos = exportar(body.formato, titulo, _version_json(c, v))
    carpeta = _carpeta_destino(c, body.carpeta_id)

    dir_carpeta = en_almacen_o_error(carpeta["ruta"])  # nunca fuera de ALMACEN_DIR (monkey test, fallo 8)
    try:
        dir_carpeta.mkdir(parents=True, exist_ok=True)
    except OSError:
        raise ErrorApi("VALIDACION", {"carpeta_id": "No es pot fer servir aquesta carpeta."})
    base = f"{pl['nombre'].split()[0]}_{v['parametros']['periodo_inicio'][:7]}_v{v['numero']}"
    # Nombre libre en la base Y en el disco; «xb» no sobrescribe nunca (exportar dos veces, monkey test)
    for n in range(1, 1000):
        nombre = f"{base}.{body.formato}" if n == 1 else f"{base}_{n}.{body.formato}"
        ruta = f"{carpeta['ruta']}/{nombre}"
        if c.uno("select 1 from archivo where carpeta_id = %s and ruta = %s", (carpeta["id"], ruta)):
            continue
        try:
            with open(dir_carpeta / nombre, "xb") as fh:
                fh.write(datos)
            break
        except FileExistsError:
            continue
    else:
        raise ErrorApi("VALIDACION", {"carpeta_id": "Hi ha massa exportacions amb aquest nom a la carpeta."}, status=409)

    a = c.uno(
        """insert into archivo (carpeta_id, nombre_archivo, ruta, hash, mime, tamano_bytes, periodo, tipo,
                                departamento_id, origen, estado_clasificacion)
           values (%s, %s, %s, %s, %s, %s, %s, 'informe', %s, 'app', 'clasificado') returning id""",
        (carpeta["id"], nombre, ruta, hashlib.sha256(datos).hexdigest(), MIME[body.formato], len(datos),
         v["parametros"]["periodo_inicio"], pl["departamento_id"]),
    )
    c.ejecutar("insert into exportacion (archivo_id, version_id, formato, version_git, creado_por) values (%s, %s, %s, %s, %s)",
               (a["id"], v["id"], body.formato, config().version_git or None, c.usuario_id))
    if i["estado"] in ("borrador", "retornado"):
        c.ejecutar("update informe set estado = 'generado' where id = %s", (informe_id,))
    c.auditar("informe", informe_id, "exportado", {"archivo": a["id"], "formato": body.formato, "version": v["numero"]})
    # Departamento propuesto (Izan): después de guardar, en otra transacción, para no deshacer la exportación si falla.
    tareas.add_task(vectorizacion.vectorizar_en_segundo_plano, a["id"])
    return _exportacion_json(c, c.uno(_EXP_SQL + " where e.archivo_id = %s", (a["id"],)))


@r.get("/archivos/{archivo_id}/contenido")
def descargar(archivo_id: int, c: Ctx = Depends(ctx, scope="function")):
    a = c.uno("select nombre_archivo, ruta, mime from archivo where id = %s", (archivo_id,))
    if not a:
        raise ErrorApi("NO_ENCONTRADO")
    f = en_almacen(a["ruta"])
    if f is None or not f.is_file():
        raise ErrorApi("NO_ENCONTRADO")
    nombre = a["nombre_archivo"]
    ascii_ = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in nombre)
    return Response(f.read_bytes(), media_type=a["mime"] or "application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(nombre)}"})
