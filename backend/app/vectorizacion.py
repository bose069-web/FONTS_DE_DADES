"""Departamento propuesto de cada archivo, con el paquete `fdd_datos` de Izan (carpeta etl/).

Reparto:
  · Izan (fdd_datos): trocear el archivo, embeddings en local (Ollama, bge-m3), perfiles de
    departamento (descripción + documentos decididos), propuesta con «revísala» por margen, decidir.
  · Bouba (aquí): cuándo se llama, quién puede decidir, «Desfés», reglas del envío y respuesta de la API.

Cuándo:
  · Al exportar (F8) → en otra transacción, después de guardar (vectorizar_en_segundo_plano).
  · Al pedir la propuesta, si todavía no hay → se intenta en el momento.
  · Al confirmar, corregir o desfer → se recalculan los perfiles (aprende de cada decisión).
"""
import logging
from contextlib import contextmanager

import psycopg
from psycopg.rows import tuple_row

from fdd_datos import vector as V
from fdd_datos.extraer import extraer

from .config import config
from .db import Ctx
from .errores import ErrorApi

log = logging.getLogger("fdd.vectorizacion")

# Las descripciones de Izan van por código EXP/QUA/…; en el esquema de Héctor los códigos son otros.
CODIGOS_IZAN = {"explotacio": "EXP", "qualitat": "QUA", "economic": "ECO", "energia": "ENE",
                "direccio": "DIR", "sistemes": "SIS"}
for _nuevo, _izan in CODIGOS_IZAN.items():
    V.DESCRIPCION.setdefault(_nuevo, V.DESCRIPCION[_izan])
V.DESCRIPCION.setdefault(
    "obres", "Obres: projectes d'obra, inversions en infraestructures, licitacions, execució i "
             "seguiment de les obres, manteniment de canonades, dipòsits i estacions.")


# ---- Modelo de embeddings ---------------------------------------------------

def embedder():
    """Ollama en producción; `hashing` (sin modelo, de Izan) para tests y demo. None = no hay IA."""
    c = config()
    if c.embeddings == "hashing":
        return V.Hashing()
    if c.embeddings == "ollama" and c.ollama_url:
        return V.Ollama(modelo=c.modelo_embedding, url=c.ollama_url)
    return None


@contextmanager
def _filas_tupla(conn):
    """fdd_datos lee filas como tuplas; la API usa diccionarios."""
    antes = conn.row_factory
    conn.row_factory = tuple_row
    try:
        yield conn
    finally:
        conn.row_factory = antes


# ---- Vectorizar y proponer (sistema) ----------------------------------------

def _ruta(conn, archivo_id: int):
    r = conn.execute("select ruta from archivo where id = %s", (archivo_id,)).fetchone()
    return config().almacen_dir / r[0].lstrip("/") if r else None


def _vectorizar(conn, archivo_id: int, emb) -> int:
    """Como V.vectorizar, pero leyendo el archivo de ALMACEN_DIR (donde lo guarda la API)."""
    ruta = _ruta(conn, archivo_id)
    frags = extraer(ruta) if ruta and ruta.is_file() else []
    if not frags:
        raise ValueError(f"La exportación {archivo_id} no tiene texto que vectorizar")
    vecs = emb.embed([t for _, t in frags])
    conn.execute("delete from fragmento where archivo_id = %s", (archivo_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "insert into fragmento (archivo_id, orden, tipo, texto, embedding, modelo_embedding) "
            "values (%s, %s, %s, %s, %s::vector, %s)",
            [(archivo_id, i, tipo, texto, V._vec(v), emb.modelo) for i, ((tipo, texto), v) in enumerate(zip(frags, vecs))])
    return len(frags)


def _proponer(conn, archivo_id: int, emb):
    if conn.execute("select count(*) from departamento_perfil").fetchone()[0] == 0:
        V.actualizar_perfiles(conn, emb)
    return V.proponer(conn, archivo_id, config().margen_minimo)


def procesar(conn, archivo_id: int) -> bool:
    """Vectoriza y propone. Devuelve False si no se ha podido (sin IA, sin texto, Ollama caído)."""
    emb = embedder()
    if emb is None:
        return False
    try:
        with conn.transaction():
            _vectorizar(conn, archivo_id, emb)
            _proponer(conn, archivo_id, emb)
        return True
    except (ValueError, LookupError, OSError) as e:
        log.warning("No se ha podido vectorizar el archivo %s: %s", archivo_id, e)
        return False


def vectorizar_en_segundo_plano(archivo_id: int):
    """Se llama después de exportar, con la exportación ya guardada (otra transacción, como pide Izan)."""
    try:
        with psycopg.connect(config().database_url, autocommit=True) as conn:
            conn.execute("set search_path = cat, public")
            procesar(conn, archivo_id)
    except psycopg.Error as e:
        log.warning("Vectorización del archivo %s: %s", archivo_id, e)


# ---- Lectura ------------------------------------------------------------------

def _es_exportacion(ctx: Ctx, archivo_id: int) -> bool:
    with ctx.sistema():
        return ctx.uno("select 1 from exportacion where archivo_id = %s", (archivo_id,)) is not None


def _ultima(ctx: Ctx, archivo_id: int) -> dict | None:
    with ctx.sistema():
        return ctx.uno("select * from propuesta_destino where archivo_id = %s order by id desc limit 1", (archivo_id,))


def _dep(ctx: Ctx, dep_id=None, codigo=None):
    if dep_id is None and codigo is None:
        return None
    d = ctx.uno("select id, codigo, nombre from departamento where id = %s or codigo = %s", (dep_id, codigo))
    return dict(d) if d else None


def enviado(ctx: Ctx, archivo_id: int) -> bool:
    with ctx.sistema():
        return ctx.uno("select exists (select 1 from envio_archivo where archivo_id = %s) as e", (archivo_id,))["e"]


def puede_decidir(ctx: Ctx, archivo_id: int) -> bool:
    """Solo la redactora del lote (activo) en el que está el archivo, y si no se ha enviado."""
    if "redactor" not in ctx.roles:
        return False
    with ctx.sistema():
        r = ctx.uno("""select exists (select 1 from incluye i join lote_revision l on l.id = i.lote_id
                       where i.archivo_id = %s and l.redactor_id = %s and l.estado <> 'anulado') as ok""",
                    (archivo_id, ctx.usuario_id))
    return r["ok"] and not enviado(ctx, archivo_id)


def _pct(x) -> float:
    return round(max(0.0, float(x)) * 100, 1)


def _json(ctx: Ctx, fila: dict) -> dict:
    from .comun import usuario_breve

    det = fila["detalle"] or {}
    punts = sorted((det.get("puntuaciones") or {}).items(), key=lambda kv: -kv[1])  # jsonb no guarda el orden
    opciones = [{"departamento": _dep(ctx, codigo=cod), "puntuacion": _pct(p)} for cod, p in punts[:3]]
    prop = None
    if fila["departamento_propuesto_id"] is not None:
        prop = {"departamento": _dep(ctx, fila["departamento_propuesto_id"]), "puntuacion": _pct(fila["puntuacion"])}
    baja = prop is None
    alternativa = None
    if baja and opciones:
        alternativa = opciones[0]
    elif prop:
        alternativa = next((o for o in opciones if o["departamento"] and o["departamento"]["id"] != prop["departamento"]["id"]), None)
    with ctx.sistema():
        m = ctx.uno("select modelo_embedding from fragmento where archivo_id = %s limit 1", (fila["archivo_id"],))
    return {
        "id": fila["id"], "archivo_id": fila["archivo_id"], "estado": fila["estado"],
        "propuesta": prop, "alternativa": alternativa if baja else None, "opciones": opciones,
        "margen": det.get("margen"), "margen_minimo": config().margen_minimo, "confianza_baja": baja,
        "departamento_final": _dep(ctx, fila["departamento_final_id"]),
        "confirmado_por": usuario_breve(ctx, fila["confirmado_por"]),
        "confirmado_en": fila["confirmado_en"].isoformat() if fila["confirmado_en"] else None,
        "modelo_embedding": m["modelo_embedding"] if m else None,
        "puede_decidir": puede_decidir(ctx, fila["archivo_id"]),
    }


def _json_manual(ctx: Ctx, archivo_id: int) -> dict:
    """Archivo que no es una exportación (no se vectoriza): el departamento es el de su clasificación."""
    with ctx.sistema():
        a = ctx.uno("select departamento_id, estado_clasificacion::text as ec from archivo where id = %s", (archivo_id,))
    decidido = a["departamento_id"] is not None and a["ec"] == "clasificado"
    return {"id": None, "archivo_id": archivo_id, "estado": "corregido" if decidido else "propuesto",
            "propuesta": None, "alternativa": None, "opciones": [], "margen": None,
            "margen_minimo": config().margen_minimo, "confianza_baja": True,
            "departamento_final": _dep(ctx, a["departamento_id"]) if decidido else None,
            "confirmado_por": None, "confirmado_en": None, "modelo_embedding": None,
            "puede_decidir": puede_decidir(ctx, archivo_id)}


def obtener(ctx: Ctx, archivo_id: int) -> dict:
    if not ctx.uno("select 1 from archivo where id = %s", (archivo_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    fila = _ultima(ctx, archivo_id)
    if fila is None:
        if not _es_exportacion(ctx, archivo_id):
            raise ErrorApi("SIN_VECTORIZAR")
        with ctx.sistema(), _filas_tupla(ctx.conn):
            ok = procesar(ctx.conn, archivo_id)
        if not ok:
            raise ErrorApi("SIN_VECTORIZAR")
        fila = _ultima(ctx, archivo_id)
    return _json(ctx, fila)


def decidido(ctx: Ctx, archivo_id: int) -> bool:
    if _es_exportacion(ctx, archivo_id):
        f = _ultima(ctx, archivo_id)
        return bool(f) and f["estado"] != "propuesto"
    with ctx.sistema():
        a = ctx.uno("select departamento_id, estado_clasificacion::text as ec from archivo where id = %s", (archivo_id,))
    return a["departamento_id"] is not None and a["ec"] == "clasificado"


# ---- Decidir, desfer, reprocesar -------------------------------------------------

def _recalcular_perfiles(ctx: Ctx):
    emb = embedder()
    if emb is None:
        return
    with ctx.sistema(), _filas_tupla(ctx.conn):
        try:
            V.actualizar_perfiles(ctx.conn, emb)
        except OSError as e:  # Ollama caído: la decisión se guarda igual
            log.warning("No se han podido recalcular los perfiles: %s", e)


def _comprobar_permiso(ctx: Ctx, archivo_id: int):
    if not ctx.uno("select 1 from archivo where id = %s", (archivo_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    if enviado(ctx, archivo_id):
        raise ErrorApi("PROPUESTA_YA_RESUELTA")
    if not puede_decidir(ctx, archivo_id):
        raise ErrorApi("SIN_PERMISO")


def decidir(ctx: Ctx, archivo_id: int, departamento_id: int | None) -> dict:
    _comprobar_permiso(ctx, archivo_id)
    elegido = _dep(ctx, departamento_id) if departamento_id is not None else None
    if departamento_id is not None and not elegido:
        raise ErrorApi("VALIDACION", {"departamento_id": "Departament no vàlid."})

    if not _es_exportacion(ctx, archivo_id):  # archivo externo: se elige a mano
        if not elegido:
            raise ErrorApi("SIN_VECTORIZAR")
        with ctx.sistema():
            ctx.ejecutar("update archivo set departamento_id = %s, estado_clasificacion = 'clasificado' where id = %s",
                         (elegido["id"], archivo_id))
        ctx.auditar("archivo", archivo_id, "departamento_manual", {"departamento": elegido["codigo"]})
        return _json_manual(ctx, archivo_id)

    fila = _ultima(ctx, archivo_id)
    if fila is None:
        try:
            obtener(ctx, archivo_id)
        except ErrorApi as e:
            if e.codigo != "SIN_VECTORIZAR" or not elegido:
                raise
            with ctx.sistema():  # sin texto o sin IA: propuesta en blanco que se corrige a mano
                ctx.ejecutar("""insert into propuesta_destino (archivo_id, puntuacion, detalle)
                                values (%s, 0, '{"manual": true}')""", (archivo_id,))
        fila = _ultima(ctx, archivo_id)
    if fila["estado"] != "propuesto":
        raise ErrorApi("VALIDACION", detalle="Ja està decidit. Fes «Desfés» per canviar-lo.", status=409)

    propuesto = _dep(ctx, fila["departamento_propuesto_id"])
    final = elegido or propuesto
    if not final:
        raise ErrorApi("VALIDACION", {"departamento_id": "Tria un departament: la proposta està en blanc."})
    with ctx.sistema(), _filas_tupla(ctx.conn):
        estado = V.decidir(ctx.conn, fila["id"], ctx.usuario_id, final["codigo"])
    _recalcular_perfiles(ctx)
    ctx.auditar("archivo", archivo_id, f"departamento_{estado}", {"departamento": final["codigo"]})
    return _json(ctx, _ultima(ctx, archivo_id))


def deshacer(ctx: Ctx, archivo_id: int) -> dict:
    """Borra la decisión (solo si el archivo no se ha enviado) y vuelve a proponer.
    Se borra para que una decisión deshecha no entrene el perfil del departamento."""
    _comprobar_permiso(ctx, archivo_id)
    if not _es_exportacion(ctx, archivo_id):
        with ctx.sistema():
            ctx.ejecutar("update archivo set estado_clasificacion = 'revisar' where id = %s", (archivo_id,))
        ctx.auditar("archivo", archivo_id, "departamento_deshecho")
        return _json_manual(ctx, archivo_id)
    fila = _ultima(ctx, archivo_id)
    if not fila or fila["estado"] == "propuesto":
        raise ErrorApi("VALIDACION", detalle="No hi ha cap decisió per desfer.", status=409)
    with ctx.sistema():
        ctx.ejecutar("delete from propuesta_destino where archivo_id = %s and estado <> 'propuesto'", (archivo_id,))
        manual = (fila["detalle"] or {}).get("manual")
        ok = False
        if not manual:
            with _filas_tupla(ctx.conn):
                emb = embedder()
                try:
                    ok = emb is not None and bool(_proponer(ctx.conn, archivo_id, emb))
                except (ValueError, LookupError, OSError):
                    ok = False
        if not ok:
            ctx.ejecutar("""insert into propuesta_destino (archivo_id, puntuacion, detalle)
                            values (%s, 0, '{"manual": true}')""", (archivo_id,))
    _recalcular_perfiles(ctx)
    ctx.auditar("archivo", archivo_id, "departamento_deshecho")
    return _json(ctx, _ultima(ctx, archivo_id))


def reprocesar(ctx: Ctx, archivos_ids: list[int], recalcular_perfiles: bool) -> dict:
    """Admin: vuelve a vectorizar exportaciones (p. ej. tras cambiar de modelo) y recalcula perfiles.
    Las propuestas abiertas se sustituyen; las decididas no se tocan."""
    if embedder() is None:
        raise ErrorApi("VALIDACION", detalle="No hi ha model d'embeddings configurat (EMBEDDINGS / OLLAMA_URL).", status=503)
    with ctx.sistema():
        ids = archivos_ids or [r["archivo_id"] for r in ctx.todos("select archivo_id from exportacion order by archivo_id")]
        if recalcular_perfiles:
            _recalcular_perfiles(ctx)
        hechos = 0
        with _filas_tupla(ctx.conn):
            for a in ids:
                hechos += procesar(ctx.conn, a)
    ctx.auditar("vectorizacion", "-", "reprocesado", {"archivos": len(ids), "vectorizados": hechos})
    return {"archivos": len(ids), "vectorizados": hechos}
