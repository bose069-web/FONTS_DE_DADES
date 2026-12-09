"""R3 · Cifras de referencia de los informes (dades sintètiques del seed).

Congela las tablas, totales, resúmenes y exportaciones que salen hoy. Si alguien toca calculo.py,
interprete.py, resumen.py, exportar.py o el seed, aquí se ve exactamente qué cifra ha cambiado.
"""
from io import BytesIO

import pytest

from conftest import OCTUBRE, exportar, sub
from snapshots import comprobar

CASOS = {
    "octubre_por_comarca": {**OCTUBRE},
    "octubre_por_tipo": {**OCTUBRE, "agrupacion": "tipo_consorciado"},
    "octubre_por_punto": {**OCTUBRE, "agrupacion": "punto_entrega"},
    "octubre_solo_municipios": {**OCTUBRE, "filtros": {"tipo_consorciado": "municipio"}},
    "octubre_solo_industrias": {**OCTUBRE, "filtros": {"tipo_consorciado": "industria"}},
    "anio_2025_por_mes": {"periodo_inicio": "2025-01-01", "periodo_fin": "2025-12-31", "agrupacion": "mes"},
    "trimestre_comparado": {"periodo_inicio": "2026-07-01", "periodo_fin": "2026-09-30",
                            "periodo_comparado": {"inicio": "2025-07-01", "fin": "2025-09-30"}},
}

PETICIONES = [
    "Treu les indústries",
    "Quita las industrias",
    "Només les indústries",
    "Agrupa per mes",
    "Agrupa por tipo",
    "Agrupa per punts",
    "Últim trimestre",
    "Treu el gràfic",
    "Treu el Baix Ebre",
]


def _version(j: dict) -> dict:
    v = j["version"]
    return {"titulo": j["titulo"], "avisos": j.get("avisos"), "parametros": v["parametros"],
            "tabla": v["tabla"], "resumen": v.get("resumen"), "referencias": v.get("resumen_referencias")}


@pytest.mark.parametrize("caso", sorted(CASOS))
def test_informe_de_referencia(api, caso):
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": CASOS[caso]})
    assert r.status_code == 201, r.text
    comprobar(f"r3_informe_{caso}", _version(r.json()))


def test_un_filtro_por_comarca(api):
    comarcas = api.como("nvalls").get("/comarcas").json()
    primera = sorted(comarcas, key=lambda c: c["codigo"])[0]
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(),
                                              "parametros": {**OCTUBRE, "filtros": {"comarcas_ids": [primera["id"]]}}})
    assert r.status_code == 201, r.text
    comprobar("r3_informe_octubre_una_comarca", {"comarca": primera["codigo"], **_version(r.json())})


def test_interpretacion_de_peticiones(api, informe):
    """F5: qué entiende el backend de cada frase (sin IA, reglas fijas)."""
    u = api.como("nvalls")
    out = {}
    for frase in PETICIONES:
        r = u.post(f"/informes/{informe['id']}/cambios", {"peticion": frase})
        if r.status_code != 201:
            out[frase] = {"http": r.status_code, "codigo": r.json().get("codigo")}
            continue
        cb = r.json()
        prev = cb.get("vista_previa") or {}
        out[frase] = {"tipo": cb["tipo"], "interpretacion": cb["interpretacion"], "estado": cb["estado"],
                      "parametros_propuestos": cb["parametros_propuestos"],
                      "total_previsto": (prev.get("tabla") or {}).get("total"), "diferencias": prev.get("diferencias")}
        d = u.post(f"/informes/{informe['id']}/cambios/{cb['id']}/descartar")
        assert d.status_code in (200, 204), d.text
    comprobar("r3_peticiones", out)


def test_cadena_de_cambios_confirmados(api, informe):
    """Varios cambios seguidos y volver a la versión 1: cada versión guarda sus cifras."""
    u = api.como("nvalls")
    totales = [informe["version"]["tabla"]["total"]["valores"]]
    for frase in ("Treu les indústries", "Agrupa per mes"):
        cb = u.post(f"/informes/{informe['id']}/cambios", {"peticion": frase}).json()
        v = u.post(f"/informes/{informe['id']}/cambios/{cb['id']}/confirmar")
        assert v.status_code == 200 and v.json()["estado"] == "confirmado", v.text
        totales.append(u.get(f"/informes/{informe['id']}").json()["version"]["tabla"]["total"]["valores"])
    r = u.post(f"/informes/{informe['id']}/versiones/1/recuperar")
    assert r.status_code in (200, 201), r.text
    final = u.get(f"/informes/{informe['id']}").json()
    totales.append(final["version"]["tabla"]["total"]["valores"])
    assert totales[-1] == totales[0], "Recuperar la v1 tiene que devolver exactamente sus cifras"
    versiones = u.get(f"/informes/{informe['id']}/versiones").json()
    comprobar("r3_cadena_de_cambios", {"totales": totales, "version_actual": final["version_actual"],
                                       "versiones": [v.get("numero") for v in versiones]})


def test_exportacion_excel(api, informe):
    from openpyxl import load_workbook

    aid = exportar(api, informe["id"], "xlsx")
    r = api.como("nvalls").get(f"/archivos/{aid}/contenido")
    assert r.status_code == 200
    wb = load_workbook(BytesIO(r.content), data_only=False)
    hojas = {ws.title: [[c for c in fila] for fila in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    comprobar("r3_export_xlsx", {"content_type": r.headers["content-type"], "hojas": hojas})


def test_exportacion_word(api, informe):
    from docx import Document

    aid = exportar(api, informe["id"], "docx")
    r = api.como("nvalls").get(f"/archivos/{aid}/contenido")
    assert r.status_code == 200
    doc = Document(BytesIO(r.content))
    comprobar("r3_export_docx", {
        "parrafos": [p.text for p in doc.paragraphs if p.text.strip()],
        "tablas": [[[c.text for c in fila.cells] for fila in t.rows] for t in doc.tables],
    })


def test_exportacion_pdf(api, informe):
    aid = exportar(api, informe["id"], "pdf")
    r = api.como("nvalls").get(f"/archivos/{aid}/contenido")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"
    assert 'filename="Subministrament_2026-10_v1.pdf"' in r.headers["content-disposition"]
