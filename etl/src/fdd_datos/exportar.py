"""Escritura de una tabla calculada a PDF, Excel o Word (F8)."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .informes import Tabla


def a_xlsx(t: Tabla, ruta: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resum"
    ws.append([t.titulo])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([t.subtitulo])
    ws.append([])
    for p in t.resumen:
        ws.append([p])
    tb = wb.create_sheet("Taula")
    tb.append(t.columnas)
    for c in tb[1]:
        c.font = Font(bold=True)
    for f in t.filas:
        tb.append(f)
    wb.save(ruta)


def a_pdf(t: Tabla, ruta: Path) -> None:
    est = getSampleStyleSheet()
    datos = [t.columnas] + [[str(x) for x in f] for f in t.filas]
    tabla = Table(datos, repeatRows=1)
    tabla.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0060A8")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
    ]))
    doc = SimpleDocTemplate(str(ruta), pagesize=A4, title=t.titulo)
    doc.build([Paragraph(t.titulo, est["Title"]), Paragraph(t.subtitulo, est["Heading3"])]
              + [Paragraph(p, est["BodyText"]) for p in t.resumen] + [Spacer(1, 12), tabla])


def a_docx(t: Tabla, ruta: Path) -> None:
    d = Document()
    d.add_heading(t.titulo, 0)
    d.add_paragraph(t.subtitulo)
    for p in t.resumen:
        d.add_paragraph(p)
    tb = d.add_table(rows=1, cols=len(t.columnas))
    for c, txt in zip(tb.rows[0].cells, t.columnas):
        c.text = txt
    for f in t.filas:
        for c, txt in zip(tb.add_row().cells, f):
            c.text = str(txt)
    d.save(ruta)


ESCRITOR = {"xlsx": a_xlsx, "pdf": a_pdf, "docx": a_docx}


def exportar(t: Tabla, ruta: Path, formato: str) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ESCRITOR[formato](t, ruta)
    return ruta
