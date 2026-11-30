"""F6 · Resumen de 2–3 frases a partir de la tabla YA calculada.

- Sin IA configurada, lo escribe una plantilla de texto.
- Con Ollama (IA local, regla 6), el modelo redacta, pero cada cifra del texto
  tiene que estar en la tabla (regla 4). Si no, se descarta y se usa la plantilla.
- Cada cifra lleva su referencia a la celda (inicio, fin, fila, columna).
"""
import re

import httpx

from .calculo import _fecha
from .config import config

MES_LARGO = ["gener", "febrer", "març", "abril", "maig", "juny", "juliol", "agost", "setembre", "octubre", "novembre", "desembre"]


def num_ca(x: float, decimales: int = 2) -> str:
    s = f"{x:,.{decimales}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _fmt(col: str, v) -> str:
    if col == "consorciados":
        return str(int(v))
    if col in ("cuota_pct", "variacion_pct"):
        return num_ca(abs(v), 1)
    return num_ca(v, 2)


def de_mes(m: int) -> str:
    nombre = MES_LARGO[m - 1]
    return f"d'{nombre}" if nombre[0] in "aeiou" else f"de {nombre}"


def _periodo(p: dict) -> str:
    ini, fin = _fecha(p["periodo_inicio"]), _fecha(p["periodo_fin"])
    if (ini.year, ini.month) == (fin.year, fin.month):
        return f"Durant el mes {de_mes(ini.month)} de {ini.year}"
    return f"Entre el mes {de_mes(ini.month)} de {ini.year} i el {de_mes(fin.month)} de {fin.year}"


NOMBRE_GRUPO = {"comarca": "la comarca", "tipo_consorciado": "el grup", "punto_entrega": "el punt d'entrega", "mes": "el mes"}


class _Texto:
    def __init__(self):
        self.partes: list[str] = []
        self.refs: list[dict] = []

    def t(self, s: str):
        self.partes.append(s)

    def cifra(self, fila: str, col: str, v):
        txt = _fmt(col, v)
        inicio = sum(len(x) for x in self.partes)
        self.partes.append(txt)
        self.refs.append({"inicio": inicio, "fin": inicio + len(txt), "fila": fila, "columna": col})

    def texto(self) -> str:
        return "".join(self.partes)


def plantilla(tabla: dict, p: dict) -> tuple[str, list[dict]]:
    tot = tabla["total"]["valores"]
    w = _Texto()
    w.t(f"{_periodo(p)} s'han subministrat ")
    w.cifra("total", "volumen_m3", tot["volumen_m3"])
    w.t(" m³ a ")
    w.cifra("total", "consorciados", tot["consorciados"])
    w.t(" consorciats. ")
    filas = tabla["filas"]
    if len(filas) > 1 and p["agrupacion"] != "mes":
        top = filas[0]
        w.t(f"{top['etiqueta']} és {NOMBRE_GRUPO[p['agrupacion']]} amb més volum: ")
        w.cifra(top["clave"], "volumen_m3", top["valores"]["volumen_m3"])
        w.t(" m³ (")
        w.cifra(top["clave"], "cuota_pct", top["valores"]["cuota_pct"])
        w.t(" % del total).")
    elif len(filas) > 1:
        top = max(filas, key=lambda f: f["valores"]["volumen_m3"])
        anio, mes = top["clave"][4:].split("-")
        w.t(f"El mes amb més volum és {MES_LARGO[int(mes) - 1]} de {anio}, amb ")
        w.cifra(top["clave"], "volumen_m3", top["valores"]["volumen_m3"])
        w.t(" m³.")
    var = tot.get("variacion_pct")
    if var is not None:
        w.t(f" Respecte al període comparat, el volum {'puja' if var >= 0 else 'baixa'} un ")
        w.cifra("total", "variacion_pct", var)
        w.t(" %.")
    return w.texto().strip(), w.refs


# ---- Validación de un texto escrito por la IA --------------------------------

_NUM = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?")


def celdas(tabla: dict) -> dict[str, tuple[str, str]]:
    """Texto formateado de cada celda -> (fila, columna)."""
    out = {}
    for fila in tabla["filas"] + [tabla["total"]]:
        for col, v in fila["valores"].items():
            if v is not None:
                out.setdefault(_fmt(col, v), (fila["clave"], col))
    return out


def validar(texto: str, tabla: dict, p: dict) -> list[dict] | None:
    """Devuelve las referencias si TODAS las cifras del texto están en la tabla; si no, None."""
    validas = celdas(tabla)
    anios = {str(_fecha(p["periodo_inicio"]).year), str(_fecha(p["periodo_fin"]).year)}
    refs = []
    for m in _NUM.finditer(texto):
        s = m.group(0)
        if s in validas:
            fila, col = validas[s]
            refs.append({"inicio": m.start(), "fin": m.end(), "fila": fila, "columna": col})
        elif s in anios or (s.isdigit() and int(s) <= 31):
            continue  # años del periodo y días: no son cifras de la tabla
        else:
            return None
    return refs


def _con_ia(tabla: dict, p: dict, base: str) -> str | None:
    c = config()
    prompt = (
        "Reescriu aquest resum d'un informe de subministrament d'aigua en 2 o 3 frases clares, en català. "
        "Fes servir EXACTAMENT les mateixes xifres, amb el mateix format, i no n'afegeixis cap altra. "
        "Respon només amb el text.\n\n" + base
    )
    try:
        r = httpx.post(f"{c.ollama_url.rstrip('/')}/api/generate", timeout=60,
                       json={"model": c.modelo_resumen, "prompt": prompt, "stream": False, "think": False})
        r.raise_for_status()
        texto = re.sub(r"<think>.*?</think>", "", r.json().get("response", ""), flags=re.S).strip()
        return texto or None
    except httpx.HTTPError:
        return None


def resumir(tabla: dict, p: dict) -> dict:
    texto, refs = plantilla(tabla, p)
    por = "plantilla"
    if config().ollama_url:
        nuevo = _con_ia(tabla, p, texto)
        if nuevo:
            nuevas = validar(nuevo, tabla, p)
            if nuevas is not None:
                texto, refs, por = nuevo, nuevas, config().modelo_resumen
    return {"resumen": texto, "resumen_referencias": refs, "resumen_generado_por": por}
