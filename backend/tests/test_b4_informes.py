"""B4 · Informes: F1–F8 con los criterios de aceptación de 03 §2."""
from decimal import Decimal
from io import BytesIO

from conftest import OCTUBRE, exportar, plantilla, sub


def suma_origen(sql, ini, fin, tipo=None):
    q = """select coalesce(sum(s.volumen_m3), 0) from cat.suministro s join cat.punto_entrega p on p.id = s.punto_id
           join cat.consorciado c on c.id = p.consorciado_id where s.periodo between %s and %s"""
    args = [ini, fin]
    if tipo:
        q += " and c.tipo = %s"
        args.append(tipo)
    return float(sql(q, args)[0][0])


def total(t):
    return t["total"]["valores"]["volumen_m3"]


def suma_filas(t):
    return float(sum(Decimal(str(f["valores"]["volumen_m3"])) for f in t["filas"]))


# ---- F1 · F2 ----------------------------------------------------------------

def test_f2_total_igual_a_origen_y_a_la_suma_de_filas(informe, sql):
    t = informe["version"]["tabla"]
    assert total(t) == round(suma_origen(sql, "2026-10-01", "2026-10-31"), 2)
    assert suma_filas(t) == total(t)
    assert informe["estado"] == "borrador" and informe["version_actual"] == 1
    assert informe["titulo"] == "Subministrament, octubre 2026"


def test_f1_solo_datos_del_periodo_y_aviso_de_meses_enteros(api, sql):
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {"periodo_inicio": "2026-08-15", "periodo_fin": "2026-09-10"}})
    assert r.status_code == 201
    j = r.json()
    assert [a["codigo"] for a in j["avisos"]] == ["MESES_ENTEROS"]
    assert j["version"]["parametros"]["periodo_inicio"] == "2026-08-01"
    assert j["version"]["parametros"]["periodo_fin"] == "2026-09-30"
    assert total(j["version"]["tabla"]) == round(suma_origen(sql, "2026-08-01", "2026-09-01"), 2)


def test_f1_periodo_sin_datos(api):
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {"periodo_inicio": "2019-01-01", "periodo_fin": "2019-01-31"}})
    assert r.status_code == 422 and r.json()["codigo"] == "PERIODO_SIN_DATOS"
    assert r.json()["missatge"].startswith("No hi ha dades")


def test_solo_subministrament_en_el_mvp(api):
    r = api.como("nvalls").post("/informes", {"plantilla_id": plantilla("sequera"), "parametros": dict(OCTUBRE)})
    assert r.status_code == 422 and "plantilla_id" in r.json()["campos"]


# ---- F3 · F4 ----------------------------------------------------------------

def test_f3_quitar_industrias_baja_exactamente_lo_que_sumaban(api, sql):
    todos = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": dict(OCTUBRE)}).json()
    mun = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {**OCTUBRE, "filtros": {"tipo_consorciado": "municipio"}}}).json()
    industrias = round(suma_origen(sql, "2026-10-01", "2026-10-31", "industria"), 2)
    assert round(total(todos["version"]["tabla"]) - total(mun["version"]["tabla"]), 2) == industrias


def test_f4_agrupar_la_suma_de_filas_es_el_total(api):
    for ag in ("comarca", "tipo_consorciado", "punto_entrega", "mes"):
        r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {
            "periodo_inicio": "2026-01-01", "periodo_fin": "2026-10-31", "agrupacion": ag}})
        t = r.json()["version"]["tabla"]
        assert suma_filas(t) == total(t), ag
    assert len(t["filas"]) == 10 and t["filas"][0]["clave"] == "mes:2026-01"


def test_f3_filtrar_por_comarca(api):
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {**OCTUBRE, "filtros": {"comarcas_ids": [1]}}})
    assert [f["etiqueta"] for f in r.json()["version"]["tabla"]["filas"]] == ["Tarragonès"]


# ---- F5 ---------------------------------------------------------------------

def test_f5_proponer_no_cambia_la_version_hasta_confirmar(api, informe):
    nv = api.como("nvalls")
    r = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Treu les indústries"})
    assert r.status_code == 201, r.text
    cb = r.json()
    assert cb["estado"] == "propuesto" and cb["interpretacion"] == ["Filtre de tipus: només municipis"]
    assert any(d["fila"] == "total" and d["columna"] == "volumen_m3" for d in cb["vista_previa"]["diferencias"])
    assert nv.get(f"/informes/{informe['id']}").json()["version_actual"] == 1  # sigue igual

    r2 = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Agrupa per mes"})
    assert r2.status_code == 409 and r2.json()["codigo"] == "CAMBIO_PENDIENTE"

    ok = nv.post(f"/informes/{informe['id']}/cambios/{cb['id']}/confirmar").json()
    assert ok["estado"] == "confirmado" and ok["version_resultado"] == 2
    inf = nv.get(f"/informes/{informe['id']}").json()
    assert inf["version_actual"] == 2 and inf["version"]["parametros"]["filtros"]["tipo_consorciado"] == "municipio"
    assert total(inf["version"]["tabla"]) == cb["vista_previa"]["tabla"]["total"]["valores"]["volumen_m3"]


def test_f5_descartar_y_peticiones_varias(api, informe):
    nv = api.como("nvalls")
    cb = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Treu el Baix Ebre i agrupa per tipus"}).json()
    assert "Sense la comarca Baix Ebre" in cb["interpretacion"] and "Agrupació: per tipus" in cb["interpretacion"]
    assert 7 not in cb["parametros_propuestos"]["filtros"]["comarcas_ids"]
    assert nv.post(f"/informes/{informe['id']}/cambios/{cb['id']}/descartar").json()["estado"] == "descartado"
    tri = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Últim trimestre"}).json()
    assert tri["parametros_propuestos"]["periodo_inicio"] == "2026-08-01"
    nv.post(f"/informes/{informe['id']}/cambios/{tri['id']}/descartar")
    graf = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Treu el gràfic"}).json()
    assert graf["tipo"] == "texto" and graf["parametros_propuestos"]["mostrar"]["grafico"] is False
    assert graf["vista_previa"]["diferencias"] == []  # no cambia cifras


def test_f5_cambio_con_controles(api, informe):
    cb = api.como("nvalls").post(f"/informes/{informe['id']}/cambios", {"parametros": {"agrupacion": "mes"}}).json()
    assert cb["tipo"] == "agrupacion" and cb["parametros_propuestos"]["agrupacion"] == "mes"


def test_f5_peticion_no_entendida(api, informe):
    r = api.como("nvalls").post(f"/informes/{informe['id']}/cambios", {"peticion": "Fes-me un cafè"})
    assert r.status_code == 422 and r.json()["codigo"] == "PETICION_NO_ENTENDIDA"


# ---- F6 ---------------------------------------------------------------------

def test_f6_cada_cifra_del_resumen_enlaza_a_su_celda(informe):
    from app.resumen import _fmt

    v = informe["version"]
    filas = {f["clave"]: f["valores"] for f in v["tabla"]["filas"]}
    filas["total"] = v["tabla"]["total"]["valores"]
    assert v["resumen"] and len(v["resumen_referencias"]) >= 3
    for ref in v["resumen_referencias"]:
        assert v["resumen"][ref["inicio"]:ref["fin"]] == _fmt(ref["columna"], filas[ref["fila"]][ref["columna"]])


def test_f6_un_texto_de_ia_con_una_cifra_inventada_se_descarta(informe):
    from app.resumen import validar

    v = informe["version"]
    bueno = v["resumen"]
    assert validar(bueno, v["tabla"], v["parametros"]) is not None
    assert validar(bueno + " Això són 123.456,78 m³ més.", v["tabla"], v["parametros"]) is None


# ---- F7 ---------------------------------------------------------------------

def test_f7_recuperar_crea_version_nueva_sin_borrar(api, informe):
    nv = api.como("nvalls")
    cb = nv.post(f"/informes/{informe['id']}/cambios", {"peticion": "Treu les indústries"}).json()
    nv.post(f"/informes/{informe['id']}/cambios/{cb['id']}/confirmar")
    r = nv.post(f"/informes/{informe['id']}/versiones/1/recuperar")
    assert r.status_code == 201 and r.json()["numero"] == 3
    assert r.json()["tabla"] == informe["version"]["tabla"]  # mismas cifras que la v1
    vs = nv.get(f"/informes/{informe['id']}/versiones").json()
    assert [v["numero"] for v in vs] == [3, 2, 1] and vs[0]["actual"]
    assert nv.post(f"/informes/{informe['id']}/versiones/3/recuperar").status_code == 422


# ---- F8 ---------------------------------------------------------------------

def test_f8_excel_con_las_mismas_cifras(api, informe, sql):
    from openpyxl import load_workbook

    aid = exportar(api, informe["id"], "xlsx")
    r = api.como("nvalls").get(f"/archivos/{aid}/contenido")
    assert r.status_code == 200
    ws = load_workbook(BytesIO(r.content)).active
    filas = [row for row in ws.iter_rows(values_only=True) if row and row[0] == "Total"]
    assert filas[0][1] == total(informe["version"]["tabla"])
    assert sql("select formato::text, version_git from cat.exportacion where archivo_id = %s", (aid,)) == [("xlsx", None)]
    assert api.como("nvalls").get(f"/informes/{informe['id']}").json()["estado"] == "generado"


def test_f8_pdf_y_word(api, informe):
    for f, magia in (("pdf", b"%PDF"), ("docx", b"PK")):
        aid = exportar(api, informe["id"], f)
        assert api.como("nvalls").get(f"/archivos/{aid}/contenido").content[:4].startswith(magia)
    exp = api.como("nvalls").get(f"/informes/{informe['id']}/exportaciones").json()
    assert len(exp) == 2 and exp[0]["nombre_archivo"].startswith("Subministrament_2026-10_v1")


# ---- Permisos ---------------------------------------------------------------

def test_permisos(api, informe):
    assert api.como("cmas").post("/informes", {"plantilla_id": sub(), "parametros": dict(OCTUBRE)}).json()["codigo"] == "SIN_PERMISO"
    # Otra redactora no ve el informe (RLS)
    assert api.como("aroig").get(f"/informes/{informe['id']}").status_code == 404
    assert api.como("aroig").post(f"/informes/{informe['id']}/cambios", {"peticion": "Agrupa per mes"}).status_code == 404
    # El admin lo ve
    assert api.como("lsoler").get(f"/informes/{informe['id']}").status_code == 200
