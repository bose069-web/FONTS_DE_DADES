"""F8 · Exportar una versión a PDF, Excel o Word con las mismas cifras que la pantalla."""
from io import BytesIO

from .resumen import num_ca

ETIQUETAS = {"volumen_m3": "Volum (m³)", "consorciados": "Consorciats", "cuota_pct": "Quota (%)", "variacion_pct": "Variació (%)"}
MIME = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _celda(col: str, v) -> str:
    if v is None:
        return "—"
    if col == "consorciados":
        return str(int(v))
    return num_ca(v, 1 if col.endswith("_pct") else 2)


def _filas_texto(tabla: dict) -> tuple[list[str], list[list[str]]]:
    cols = [c["clave"] for c in tabla["columnas"]]
    cab = [""] + [ETIQUETAS.get(c, c) for c in cols]
    filas = [[f["etiqueta"]] + [_celda(c, f["valores"].get(c)) for c in cols] for f in tabla["filas"] + [tabla["total"]]]
    return cab, filas


def a_xlsx(titulo: str, version: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Taula"
    ws.append([titulo])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Versió {version['numero']}"])
    ws.append([])
    tabla = version["tabla"]
    cols = [c["clave"] for c in tabla["columnas"]]
    ws.append([""] + [ETIQUETAS.get(c, c) for c in cols])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for f in tabla["filas"] + [tabla["total"]]:
        ws.append([f["etiqueta"]] + [f["valores"].get(c) for c in cols])  # números de verdad, no texto
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for fila in ws.iter_rows(min_row=5, min_col=2):
        for c in fila:
            c.number_format = "#,##0.00"
    ws.column_dimensions["A"].width = 32
    if version.get("resumen"):
        r = wb.create_sheet("Resum")
        r.append([version["resumen"]])
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def a_docx(titulo: str, version: dict) -> bytes:
    from docx import Document

    d = Document()
    d.add_heading(titulo, level=1)
    d.add_paragraph(f"Versió {version['numero']}")
    if version.get("resumen"):
        d.add_paragraph(version["resumen"])
    cab, filas = _filas_texto(version["tabla"])
    t = d.add_table(rows=1, cols=len(cab))
    t.style = "Table Grid"
    for i, h in enumerate(cab):
        t.rows[0].cells[i].text = h
    for f in filas:
        cells = t.add_row().cells
        for i, v in enumerate(f):
            cells[i].text = v
    out = BytesIO()
    d.save(out)
    return out.getvalue()


def a_pdf(titulo: str, version: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, title=titulo)
    st = getSampleStyleSheet()
    partes = [Paragraph(titulo, st["Title"]), Paragraph(f"Versió {version['numero']}", st["Normal"]), Spacer(1, 12)]
    if version.get("resumen"):
        partes += [Paragraph(version["resumen"], st["BodyText"]), Spacer(1, 12)]
    cab, filas = _filas_texto(version["tabla"])
    t = Table([cab] + filas, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.black),
        ("LINEABOVE", (0, -1), (-1, -1), 0.6, colors.black),
    ]))
    partes.append(t)
    doc.build(partes)
    return out.getvalue()


def exportar(formato: str, titulo: str, version: dict) -> bytes:
    return {"pdf": a_pdf, "xlsx": a_xlsx, "docx": a_docx}[formato](titulo, version)
