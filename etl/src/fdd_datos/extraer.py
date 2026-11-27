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


def _filas_a_fragmentos(titulo: str, cabecera: list[str], filas: list[list]) -> list[Fragmento]:
    out = []
    for i in range(0, len(filas), FILAS_POR_FRAGMENTO):
        lineas = ["; ".join(f"{h}: {v}" for h, v in zip(cabecera, f) if str(v).strip())
                  for f in filas[i:i + FILAS_POR_FRAGMENTO]]
        out.append(("tabla", f"{titulo} · " + " | ".join(lineas)))
    return out


def _parrafos_a_fragmentos(titulo: str, parrafos: list[str], tipo: str) -> list[Fragmento]:
    """Junta párrafos hasta MAX_CARACTERES por fragmento."""
    out, actual = [], ""
    for p in (_limpia(x) for x in parrafos):
        if not p:
            continue
        if actual and len(actual) + len(p) > MAX_CARACTERES:
            out.append((tipo, f"{titulo} · {actual}"))
            actual = ""
        actual = f"{actual} {p}".strip()
    if actual:
        out.append((tipo, f"{titulo} · {actual}"))
    return out


def de_xlsx(ruta: Path) -> list[Fragmento]:
    wb = load_workbook(ruta, read_only=True, data_only=True)
    titulo, out = ruta.stem, []
    for ws in wb.worksheets:
        filas = [[c for c in r] for r in ws.iter_rows(values_only=True)]
        filas = [[("" if c is None else c) for c in r] for r in filas if any(c not in (None, "") for c in r)]
        if not filas:
            continue
        if ws.title.lower().startswith(("resum", "resumen")):
            titulo = _limpia(str(filas[0][0])) or titulo
            texto = [str(r[0]) for r in filas[1:]]
            out += _parrafos_a_fragmentos(titulo, texto, "resumen")
        elif len(filas[0]) > 1 and all(isinstance(c, str) for c in filas[0]):
            out += _filas_a_fragmentos(titulo, [str(c) for c in filas[0]], filas[1:])
        else:
            out += _parrafos_a_fragmentos(titulo, [" ".join(map(str, r)) for r in filas], "texto")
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
