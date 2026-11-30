"""F1–F4 · La tabla la calcula el código, nunca la IA (regla 2).

Informe de Subministrament: volumen suministrado por punto de entrega y mes
(tabla `suministro`), con filtros (F3) y agrupación (F4).
"""
import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .errores import ErrorApi

MESES_CA = ["gen.", "febr.", "març", "abr.", "maig", "juny", "jul.", "ag.", "set.", "oct.", "nov.", "des."]
TIPOS_CA = {"municipio": "Municipis", "industria": "Indústries"}
AGRUPACIONES = ("comarca", "tipo_consorciado", "punto_entrega", "mes")


def _fecha(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def ultimo_dia(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def normalizar(parametros: dict) -> tuple[dict, list[dict]]:
    """Deja el periodo en meses enteros y rellena valores por defecto. Devuelve avisos."""
    p = dict(parametros)
    ini, fin = _fecha(p["periodo_inicio"]), _fecha(p["periodo_fin"])
    if fin < ini:
        raise ErrorApi("VALIDACION", {"periodo_fin": "Ha de ser posterior a l'inici."})
    avisos = []
    if ini.day != 1 or fin != ultimo_dia(fin):
        avisos.append({
            "codigo": "MESES_ENTEROS",
            "missatge": "Les dades són mensuals: entren els mesos sencers.",
            "mensaje": "Los datos son mensuales: entran los meses enteros.",
        })
    p["periodo_inicio"] = date(ini.year, ini.month, 1).isoformat()
    p["periodo_fin"] = ultimo_dia(fin).isoformat()
    comp = p.get("periodo_comparado")
    if comp:
        ci, cf = _fecha(comp["inicio"]), _fecha(comp["fin"])
        p["periodo_comparado"] = {"inicio": date(ci.year, ci.month, 1).isoformat(), "fin": ultimo_dia(cf).isoformat()}
    else:
        p["periodo_comparado"] = None
    f = dict(p.get("filtros") or {})
    p["filtros"] = {
        "comarcas_ids": sorted(set(f.get("comarcas_ids") or [])),
        "tipo_consorciado": f.get("tipo_consorciado"),
        "punto_entrega_id": f.get("punto_entrega_id"),
    }
    p["agrupacion"] = p.get("agrupacion") or "comarca"
    if p["agrupacion"] not in AGRUPACIONES:
        raise ErrorApi("VALIDACION", {"agrupacion": "Valor no permès."})
    m = {"resumen": True, "tabla": True, "grafico": True}
    m.update(p.get("mostrar") or {})
    p["mostrar"] = m
    return p, avisos


def leer_filas(ctx, ini: str, fin: str, filtros: dict) -> list[dict]:
    sql = """
      select s.periodo, s.volumen_m3, pe.id as punto_id, pe.nombre as punto,
             c.id as consorciado_id, c.tipo::text as tipo, co.id as comarca_id, co.nombre as comarca
      from suministro s
      join punto_entrega pe on pe.id = s.punto_id
      join consorciado c    on c.id = pe.consorciado_id
      join comarca co       on co.id = c.comarca_id
      where s.periodo between %(ini)s and %(fin)s"""
    args = {"ini": ini, "fin": fin}
    if filtros.get("comarcas_ids"):
        sql += " and co.id = any(%(com)s)"
        args["com"] = list(filtros["comarcas_ids"])
    if filtros.get("tipo_consorciado"):
        sql += " and c.tipo = %(tipo)s::cat.tipo_consorciado"
        args["tipo"] = filtros["tipo_consorciado"]
    if filtros.get("punto_entrega_id"):
        sql += " and pe.id = %(punto)s"
        args["punto"] = filtros["punto_entrega_id"]
    return ctx.todos(sql, args)


def _clave(f: dict, agrupacion: str) -> tuple[str, str, tuple]:
    if agrupacion == "comarca":
        return f"comarca:{f['comarca_id']}", f["comarca"], (f["comarca"],)
    if agrupacion == "tipo_consorciado":
        return f"tipo:{f['tipo']}", TIPOS_CA[f["tipo"]], (f["tipo"],)
    if agrupacion == "punto_entrega":
        return f"punto:{f['punto_id']}", f["punto"], (f["punto"],)
    p = f["periodo"]
    return f"mes:{p:%Y-%m}", f"{MESES_CA[p.month - 1]} {p.year}", (p.isoformat(),)


def _agrupar(filas: list[dict], agrupacion: str):
    vol = defaultdict(Decimal)
    cons = defaultdict(set)
    etiq, orden = {}, {}
    for f in filas:
        k, e, o = _clave(f, agrupacion)
        vol[k] += Decimal(f["volumen_m3"])
        cons[k].add(f["consorciado_id"])
        etiq[k], orden[k] = e, o
    return vol, cons, etiq, orden


def r2(x: Decimal) -> float:
    return float(round(x, 2))


def calcular_tabla(ctx, p: dict) -> dict:
    filas = leer_filas(ctx, p["periodo_inicio"], p["periodo_fin"], p["filtros"])
    if not filas:
        raise ErrorApi("PERIODO_SIN_DATOS")
    ag = p["agrupacion"]
    vol, cons, etiq, orden = _agrupar(filas, ag)
    total = sum(vol.values(), Decimal(0))

    comp_vol, comp_total = None, None
    if p.get("periodo_comparado"):
        cf = leer_filas(ctx, p["periodo_comparado"]["inicio"], p["periodo_comparado"]["fin"], p["filtros"])
        comp_vol = _agrupar(cf, ag)[0]
        comp_total = sum(comp_vol.values(), Decimal(0))
        if ag == "mes":  # se compara el 1.º mes con el 1.º mes del otro periodo, etc.
            actuales, previos = sorted(vol), sorted(comp_vol)
            comp_vol = {k: comp_vol[previos[i]] for i, k in enumerate(actuales) if i < len(previos)}

    def variacion(actual: Decimal, antes: Decimal | None):
        if antes is None or antes == 0:
            return None
        return float(round((actual - antes) / antes * 100, 1))

    claves = sorted(vol, key=lambda k: orden[k]) if ag == "mes" else sorted(vol, key=lambda k: (-vol[k], etiq[k]))
    columnas = [{"clave": "volumen_m3", "unidad": "m3"}, {"clave": "consorciados", "unidad": "count"},
                {"clave": "cuota_pct", "unidad": "%"}]
    if comp_vol is not None:
        columnas.append({"clave": "variacion_pct", "unidad": "%"})

    tabla_filas = []
    for k in claves:
        v = {"volumen_m3": r2(vol[k]), "consorciados": len(cons[k]),
             "cuota_pct": float(round(vol[k] / total * 100, 1)) if total else None}
        if comp_vol is not None:
            v["variacion_pct"] = variacion(vol[k], comp_vol.get(k))
        tabla_filas.append({"clave": k, "etiqueta": etiq[k], "valores": v})

    tv = {"volumen_m3": r2(total), "consorciados": len({f["consorciado_id"] for f in filas}), "cuota_pct": 100.0}
    if comp_vol is not None:
        tv["variacion_pct"] = variacion(total, comp_total)
    return {"columnas": columnas, "filas": tabla_filas, "total": {"clave": "total", "etiqueta": "Total", "valores": tv}}


def diferencias(antes: dict, despues: dict) -> list[dict]:
    def mapa(t):
        m = {f["clave"]: f["valores"] for f in t["filas"]}
        m["total"] = t["total"]["valores"]
        return m

    a, d = mapa(antes), mapa(despues)
    out = []
    for fila in list(a) + [k for k in d if k not in a]:
        va, vd = a.get(fila, {}), d.get(fila, {})
        for col in sorted(set(va) | set(vd)):
            if va.get(col) != vd.get(col):
                out.append({"fila": fila, "columna": col, "antes": va.get(col), "despues": vd.get(col)})
    return out


def titulo(plantilla_nombre: str, p: dict) -> str:
    ini, fin = _fecha(p["periodo_inicio"]), _fecha(p["periodo_fin"])
    nombre = plantilla_nombre.replace(" mensual", "")
    mes = lambda d: f"{['gener','febrer','març','abril','maig','juny','juliol','agost','setembre','octubre','novembre','desembre'][d.month-1]} {d.year}"
    if (ini.year, ini.month) == (fin.year, fin.month):
        return f"{nombre}, {mes(ini)}"
    return f"{nombre}, {mes(ini)} – {mes(fin)}"
