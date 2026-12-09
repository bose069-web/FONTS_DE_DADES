"""Extracción de texto de una exportación (PDF, Excel o Word) en fragmentos para vectorizar.

Cada fragmento lleva delante el título del documento, para que una fila de tabla suelta
siga teniendo contexto. Las filas de tabla se agrupan de FILAS_POR_FRAGMENTO en
FILAS_POR_FRAGMENTO para no generar cientos de vectores en informes por municipio.
"""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

FILAS_POR_FRAGMENTO = 5
MAX_CARACTERES = 900
MAX_FRAGMENTOS = 60

Fragmento = tuple[str, str]          # (tipo: resumen|tabla|texto, texto)


def _limpia(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


# Línea «Versió 3» que el backend pone debajo del título: no dice nada del contenido.
_VERSION = re.compile(r"versi[óo] \d+", re.IGNORECASE)


def _celda(h, v) -> str:
    return f"{h}: {v}" if str(h).strip() else str(v)


def _filas_a_fragmentos(titulo: str, cabecera: list[str], filas: list[list]) -> list[Fragmento]:
    out = []
    for i in range(0, len(filas), FILAS_POR_FRAGMENTO):
        lineas = ["; ".join(_celda(h, v) for h, v in zip(cabecera, f) if str(v).strip())
                  for f in filas[i:i + FILAS_POR_FRAGMENTO]]
        out.append(("tabla", f"{titulo} · " + " | ".join(lineas)))
    return out


def _parrafos_a_fragmentos(titulo: str, parrafos: list[str], tipo: str) -> list[Fragmento]:
    """Junta párrafos hasta MAX_CARACTERES por fragmento."""
    out, actual = [], ""
    for p in (_limpia(x) for x in parrafos):
        if not p or p == titulo or _VERSION.fullmatch(p):
            continue
        if actual and len(actual) + len(p) > MAX_CARACTERES:
            out.append((tipo, f"{titulo} · {actual}"))
            actual = ""
        actual = f"{actual} {p}".strip()
    if actual:
        out.append((tipo, f"{titulo} · {actual}"))
    return out


def _valores(fila: list) -> list:
    return [c for c in fila if str(c).strip()]


def _es_cabecera(fila: list) -> bool:
    v = _valores(fila)
    return len(v) > 1 and all(isinstance(c, str) for c in v)


def de_xlsx(ruta: Path) -> list[Fragmento]:
    """Vale para los dos Excel que hay: el del ETL (hoja Resum con título y texto, y hoja Taula
    con la cabecera en la primera fila) y el del backend (hoja Taula con título, «Versió N» y
    luego la tabla, y hoja Resum con solo el resumen)."""
    wb = load_workbook(ruta, read_only=True, data_only=True)
    hojas = []
    for ws in wb.worksheets:
        filas = [[("" if c is None else c) for c in r] for r in ws.iter_rows(values_only=True)]
        hojas.append((ws.title.lower(), [f for f in filas if _valores(f)]))

    # Título: la primera fila de una sola celda, en cualquier hoja
    titulo = ruta.stem
    for _, filas in hojas:
        if filas and len(_valores(filas[0])) == 1:
            titulo = _limpia(str(_valores(filas[0])[0]))
            break

    out = []
    for nombre, filas in hojas:
        lineas = lambda fs: [" ".join(map(str, _valores(f))) for f in fs]  # noqa: E731
        if nombre.startswith(("resum", "resumen")):
            out += _parrafos_a_fragmentos(titulo, lineas(filas), "resumen")
            continue
        i = next((n for n, f in enumerate(filas) if _es_cabecera(f)), None)
        if i is None:
            out += _parrafos_a_fragmentos(titulo, lineas(filas), "texto")
        else:
            out += _parrafos_a_fragmentos(titulo, lineas(filas[:i]), "texto")
            out += _filas_a_fragmentos(titulo, [str(c) for c in filas[i]], filas[i + 1:])
    return out


def de_pdf(ruta: Path) -> list[Fragmento]:
    texto = "\n".join(p.extract_text() or "" for p in PdfReader(ruta).pages)
    lineas = [x for x in texto.splitlines() if x.strip()]
    titulo = _limpia(lineas[0]) if lineas else ruta.stem
    return _parrafos_a_fragmentos(titulo, lineas[1:], "texto")


def de_docx(ruta: Path) -> list[Fragmento]:
    d = Document(ruta)
    parrafos = [p.text for p in d.paragraphs if p.text.strip()]
    titulo = _limpia(parrafos[0]) if parrafos else ruta.stem
    out = _parrafos_a_fragmentos(titulo, parrafos[1:], "texto")
    for t in d.tables:
        filas = [[c.text for c in r.cells] for r in t.rows]
        if filas:
            out += _filas_a_fragmentos(titulo, filas[0], filas[1:])
    return out


LECTOR = {".xlsx": de_xlsx, ".pdf": de_pdf, ".docx": de_docx}


def extraer(ruta: Path) -> list[Fragmento]:
    lector = LECTOR.get(ruta.suffix.lower())
    if lector is None:
        raise ValueError(f"Formato no soportado: {ruta.suffix}")
    return lector(ruta)[:MAX_FRAGMENTOS]
