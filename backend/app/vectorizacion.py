"""Servicio de departamento propuesto (E-R v1.1, figura 10).

Izan guarda los fragmentos de cada exportación con su embedding (tabla `fragmento`).
Aquí: vector del archivo (media ponderada) → coseno contra el perfil de cada
departamento → propuesta + segunda opción. Las cifras las calcula el código (regla 2).
"""
import math

from .config import config
from .db import Ctx
from .errores import ErrorApi

PESO = {"titulo": 2.0, "resumen": 2.0, "cuerpo": 1.0, "tabla": 1.0}


def _parse(v) -> list[float]:
    if isinstance(v, str):
        return [float(x) for x in v.strip("[]").split(",")]
    return list(v)


def _lit(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


def _normalizar(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def vector_archivo(ctx: Ctx, archivo_id: int) -> list[float] | None:
    filas = ctx.todos(
        "select tipo::text, embedding::text from fragmento where archivo_id = %s and modelo_embedding = %s",
        (archivo_id, config().modelo_embedding),
    )
    if not filas:
        return None
    acc, peso_total = None, 0.0
    for f in filas:
        w = PESO.get(f["tipo"], 1.0)
        v = _parse(f["embedding"])
        acc = [w * x for x in v] if acc is None else [a + w * x for a, x in zip(acc, v)]
        peso_total += w
    return _normalizar([a / peso_total for a in acc])


def opciones(ctx: Ctx, vector: list[float], n: int = 2) -> list[dict]:
    filas = ctx.todos(
        """select p.departamento_id, d.codigo, d.nombre, 1 - (p.embedding <=> %s::vector) as similitud
           from departamento_perfil p join departamento d on d.id = p.departamento_id
           where p.modelo_embedding = %s and p.n_muestras > 0
           order by p.embedding <=> %s::vector limit %s""",
        (_lit(vector), config().modelo_embedding, _lit(vector), n),
    )
    return [{"departamento": {"id": f["departamento_id"], "codigo": f["codigo"], "nombre": f["nombre"]},
             "puntuacion": round(max(0.0, min(1.0, float(f["similitud"]))) * 100, 1)} for f in filas]


def _dep(ctx: Ctx, dep_id):
    if dep_id is None:
        return None
    d = ctx.uno("select id, codigo, nombre from departamento where id = %s", (dep_id,))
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


def _json(ctx: Ctx, fila: dict, alternativa: dict | None) -> dict:
    from .comun import usuario_breve

    umbral = config().umbral_departamento
    prop = None
    if fila["departamento_propuesto_id"] is not None:
        prop = {"departamento": _dep(ctx, fila["departamento_propuesto_id"]), "puntuacion": float(fila["puntuacion"])}
    baja = prop is None or prop["puntuacion"] < umbral
    return {
        "id": fila["id"], "archivo_id": fila["archivo_id"], "estado": fila["estado"],
        "propuesta": prop, "alternativa": alternativa if baja else None,
        "umbral": umbral, "confianza_baja": baja,
        "departamento_final": _dep(ctx, fila["departamento_final_id"]),
        "confirmado_por": usuario_breve(ctx, fila["confirmado_por"]),
        "confirmado_en": fila["confirmado_en"].isoformat() if fila["confirmado_en"] else None,
        "modelo_embedding": fila["modelo_embedding"],
        "puede_decidir": puede_decidir(ctx, fila["archivo_id"]),
    }


def obtener(ctx: Ctx, archivo_id: int, calcular: bool = True) -> dict:
    """Devuelve la propuesta del archivo; si no existe, la calcula y la guarda."""
    if not ctx.uno("select 1 from archivo where id = %s", (archivo_id,)):
        raise ErrorApi("NO_ENCONTRADO")
    with ctx.sistema():
        fila = ctx.uno("select * from propuesta_destino where archivo_id = %s", (archivo_id,))
        vector = vector_archivo(ctx, archivo_id)
        ops = opciones(ctx, vector) if vector else []
        if fila is None:
            if not calcular or not ops:
                raise ErrorApi("SIN_VECTORIZAR")
            fila = ctx.uno(
                """insert into propuesta_destino (archivo_id, departamento_propuesto_id, puntuacion, modelo_embedding)
                   values (%s, %s, %s, %s) returning *""",
                (archivo_id, ops[0]["departamento"]["id"], ops[0]["puntuacion"], config().modelo_embedding),
            )
    alternativa = None
    if fila["departamento_propuesto_id"] is not None:
        alternativa = next((o for o in ops if o["departamento"]["id"] != fila["departamento_propuesto_id"]), None)
    elif ops:
        alternativa = ops[0]
    return _json(ctx, fila, alternativa)


def recalcular_perfil(ctx: Ctx, dep_id: int):
    """Perfil = media de los vectores de los archivos ya decididos para ese departamento.
    Se recalcula entero (al decidir, al deshacer o al cambiar de modelo): simple y sin errores acumulados."""
    with ctx.sistema():
        ids = [r["archivo_id"] for r in ctx.todos(
            "select archivo_id from propuesta_destino where departamento_final_id = %s and estado <> 'pendiente'", (dep_id,))]
        vectores = [v for v in (vector_archivo(ctx, a) for a in ids) if v]
        if not vectores:
            ctx.ejecutar("delete from departamento_perfil where departamento_id = %s", (dep_id,))
            return
        media = [sum(xs) / len(vectores) for xs in zip(*vectores)]
        ctx.ejecutar(
            """insert into departamento_perfil (departamento_id, embedding, modelo_embedding, n_muestras, actualizado_en)
               values (%s, %s::vector, %s, %s, now())
               on conflict (departamento_id) do update set embedding = excluded.embedding,
                 modelo_embedding = excluded.modelo_embedding, n_muestras = excluded.n_muestras, actualizado_en = now()""",
            (dep_id, _lit(media), config().modelo_embedding, len(vectores)),
        )


def decidir(ctx: Ctx, archivo_id: int, departamento_id: int | None) -> dict:
    if not puede_decidir(ctx, archivo_id):
        if enviado(ctx, archivo_id) and ctx.uno("select 1 from archivo where id = %s", (archivo_id,)):
            raise ErrorApi("PROPUESTA_YA_RESUELTA")
        raise ErrorApi("SIN_PERMISO")
    with ctx.sistema():
        fila = ctx.uno("select * from propuesta_destino where archivo_id = %s", (archivo_id,))
    if fila is None:
        try:
            obtener(ctx, archivo_id)
        except ErrorApi as e:
            if e.codigo != "SIN_VECTORIZAR" or departamento_id is None:
                raise
            with ctx.sistema():  # sin vector: se elige a mano
                ctx.ejecutar("insert into propuesta_destino (archivo_id) values (%s)", (archivo_id,))
        with ctx.sistema():
            fila = ctx.uno("select * from propuesta_destino where archivo_id = %s", (archivo_id,))
    final = departamento_id or fila["departamento_propuesto_id"]
    if not _dep(ctx, final):
        raise ErrorApi("VALIDACION", {"departamento_id": "Departament no vàlid."})
    estado = "confirmado" if final == fila["departamento_propuesto_id"] else "cambiado"
    anterior = fila["departamento_final_id"]
    with ctx.sistema():
        ctx.ejecutar(
            """update propuesta_destino set estado = %s, departamento_final_id = %s, confirmado_por = %s, confirmado_en = now()
               where id = %s""", (estado, final, ctx.usuario_id, fila["id"]))
    for d in {final, anterior} - {None}:
        recalcular_perfil(ctx, d)
    ctx.auditar("archivo", archivo_id, "departamento_confirmado" if estado == "confirmado" else "departamento_cambiado",
                {"departamento": final})
    return obtener(ctx, archivo_id)


def deshacer(ctx: Ctx, archivo_id: int) -> dict:
    if enviado(ctx, archivo_id):
        raise ErrorApi("PROPUESTA_YA_RESUELTA")
    if not puede_decidir(ctx, archivo_id):
        raise ErrorApi("SIN_PERMISO")
    with ctx.sistema():
        fila = ctx.uno("select * from propuesta_destino where archivo_id = %s", (archivo_id,))
        if not fila:
            raise ErrorApi("NO_ENCONTRADO")
        ctx.ejecutar("""update propuesta_destino set estado = 'pendiente', departamento_final_id = null,
                        confirmado_por = null, confirmado_en = null where id = %s""", (fila["id"],))
    if fila["departamento_final_id"]:
        recalcular_perfil(ctx, fila["departamento_final_id"])
    ctx.auditar("archivo", archivo_id, "departamento_deshecho", None)
    return obtener(ctx, archivo_id)


def decidido(ctx: Ctx, archivo_id: int) -> bool:
    with ctx.sistema():
        r = ctx.uno("select estado::text from propuesta_destino where archivo_id = %s", (archivo_id,))
    return bool(r) and r["estado"] != "pendiente"


def reprocesar(ctx: Ctx, archivos_ids: list[int], recalcular_perfiles: bool) -> dict:
    """Tras cambiar de modelo: borra las propuestas pendientes (se recalculan al pedirlas)
    y vuelve a calcular los perfiles. Vectorizar de nuevo los textos es del ETL de Izan."""
    with ctx.sistema():
        if archivos_ids:
            borradas = ctx.ejecutar("delete from propuesta_destino where estado = 'pendiente' and archivo_id = any(%s)",
                                    (archivos_ids,)).rowcount
        else:
            borradas = ctx.ejecutar("delete from propuesta_destino where estado = 'pendiente'").rowcount
        deps = [r["id"] for r in ctx.todos("select id from departamento")]
    if recalcular_perfiles:
        for d in deps:
            recalcular_perfil(ctx, d)
    ctx.auditar("vectorizacion", "-", "reprocesado", {"propuestas_borradas": borradas})
    return {"propuestas_borradas": borradas, "perfiles_recalculados": len(deps) if recalcular_perfiles else 0}
