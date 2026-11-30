"""F5 · Traduce una petición en lenguaje natural a parámetros nuevos.

Reglas fijas (sin IA), en catalán y castellano, como en la maqueta:
«Treu les indústries», «Agrupa per mes», «Treu el Baix Ebre», «Últim trimestre», «Treu el gràfic».
"""
import re
import unicodedata
from copy import deepcopy
from datetime import date

from .calculo import ultimo_dia
from .errores import ErrorApi


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", s.replace("·", "")).strip()


QUITAR = r"\b(?:treu|treure|elimina|sense|quita|quitar|sin|excluye|exclou)"
SOLO = r"\b(?:nomes|solo|solamente|unicament)"

AGRUP = {
    "comarca": r"comarca", "tipo_consorciado": r"tipus|tipo", "punto_entrega": r"punts?|puntos?",
    "mes": r"mes|mesos|meses",
}


def _restar_meses(d: date, n: int) -> date:
    y, m = d.year, d.month - n
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def interpretar(peticion: str, actuales: dict, comarcas: list[dict], ultimo_mes_con_datos: date) -> tuple[dict, list[str], str]:
    """Devuelve (cambios en parámetros, frases de interpretación, tipo de cambio)."""
    t = _norm(peticion)
    p = deepcopy(actuales)
    frases: list[str] = []
    tipos: set[str] = set()

    def filtros():
        p.setdefault("filtros", {})
        return p["filtros"]

    # Tipo de consorciado
    if re.search(rf"{QUITAR} (?:les |las |els |los )?industri", t) or re.search(rf"{SOLO} (?:els |los )?municipi", t):
        filtros()["tipo_consorciado"] = "municipio"
        frases.append("Filtre de tipus: només municipis")
        tipos.add("filtro")
    elif re.search(rf"{QUITAR} (?:els |los )?municipi", t) or re.search(rf"{SOLO} (?:les |las )?industri", t):
        filtros()["tipo_consorciado"] = "industria"
        frases.append("Filtre de tipus: només indústries")
        tipos.add("filtro")
    elif re.search(r"(?:tots|todos) (?:els |los )?(?:consorciats|consorciados)", t):
        filtros()["tipo_consorciado"] = None
        frases.append("Filtre de tipus: tots")
        tipos.add("filtro")

    # Agrupación
    m = re.search(r"agrupa(?:r)? (?:per|por) (?:el |la |els |les |los |las )?(\w+)", t)
    if m:
        palabra = m.group(1)
        for ag, patron in AGRUP.items():
            if re.fullmatch(patron, palabra):
                p["agrupacion"] = ag
                frases.append(f"Agrupació: per {palabra}")
                tipos.add("agrupacion")
                break
        else:
            raise ErrorApi("PETICION_NO_ENTENDIDA")

    # Comarcas
    for c in comarcas:
        n = _norm(c["nombre"])
        ids_todas = [x["id"] for x in comarcas]
        if re.search(rf"{QUITAR} (?:el |la |l |els |les |los |las )?{re.escape(n)}\b", t):
            actuales_ids = filtros().get("comarcas_ids") or ids_todas
            filtros()["comarcas_ids"] = sorted(i for i in actuales_ids if i != c["id"])
            frases.append(f"Sense la comarca {c['nombre']}")
            tipos.add("filtro")
        elif re.search(rf"{SOLO} (?:el |la |l )?{re.escape(n)}\b", t):
            filtros()["comarcas_ids"] = [c["id"]]
            frases.append(f"Només la comarca {c['nombre']}")
            tipos.add("filtro")
    if re.search(r"(?:totes|todas) (?:les |las )?comarques|todas las comarcas", t):
        filtros()["comarcas_ids"] = []
        frases.append("Totes les comarques")
        tipos.add("filtro")

    # Periodo
    fin = ultimo_mes_con_datos
    if re.search(r"ultim trimestre|ultimo trimestre", t):
        p["periodo_inicio"], p["periodo_fin"] = _restar_meses(fin, 2).isoformat(), ultimo_dia(fin).isoformat()
        frases.append("Període: últims 3 mesos amb dades")
        tipos.add("filtro")
    elif re.search(r"ultim mes|ultimo mes", t):
        p["periodo_inicio"], p["periodo_fin"] = date(fin.year, fin.month, 1).isoformat(), ultimo_dia(fin).isoformat()
        frases.append("Període: últim mes amb dades")
        tipos.add("filtro")
    elif m := re.search(r"(?:ultim|ultimo) (?:any|ano)|any (\d{4})|ano (\d{4})", t):
        anio = int(m.group(1) or m.group(2) or fin.year)
        p["periodo_inicio"], p["periodo_fin"] = date(anio, 1, 1).isoformat(), date(anio, 12, 31).isoformat()
        frases.append(f"Període: any {anio}")
        tipos.add("filtro")

    # Qué se muestra (no cambia cifras)
    for clave, patron in (("grafico", r"grafic|grafico"), ("tabla", r"taula|tabla"), ("resumen", r"resum|resumen")):
        if re.search(rf"{QUITAR} (?:el |la )?(?:{patron})", t) or re.search(rf"(?:amaga|oculta) (?:el |la )?(?:{patron})", t):
            p.setdefault("mostrar", {})[clave] = False
            frases.append(f"Amaga: {clave}")
            tipos.add("texto")
        elif re.search(rf"(?:mostra|muestra|ensenya|posa|pon) (?:el |la )?(?:{patron})", t):
            p.setdefault("mostrar", {})[clave] = True
            frases.append(f"Mostra: {clave}")
            tipos.add("texto")

    if not frases:
        raise ErrorApi("PETICION_NO_ENTENDIDA")
    tipo = "filtro" if "filtro" in tipos else ("agrupacion" if "agrupacion" in tipos else "texto")
    return p, frases, tipo
