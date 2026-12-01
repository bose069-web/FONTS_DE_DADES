"""Departamento propuesto con el paquete de Izan (fdd_datos).

Los tests usan sus embeddings `hashing` (sin modelo): comprueban el flujo y las reglas,
no el acierto. El acierto con bge-m3 lo mide Izan (`fdd-datos` → evaluar).
"""
from app.config import config
from conftest import USUARIOS


def prop(api, a, quien="nvalls"):
    return api.como(quien).get(f"/archivos/{a}/departamento-propuesto")


def aprobar(api, lote, a):
    r = api.como("cmas").put(f"/lotes/{lote['id']}/archivos/{a}/decision", {"decision": "aprobado"})
    assert r.status_code == 200, r.text


def destinatario(sql):
    return sql("select id from cat.destinatario where tipo = 'direccion'")[0][0]


def test_al_exportar_se_vectoriza_y_se_propone(api, lote, sql):
    a = lote["archivos"][0]
    assert sql("select count(*) from cat.fragmento where archivo_id = %s", (a,))[0][0] >= 1
    assert sql("select count(*) from cat.departamento_perfil")[0][0] == 7  # perfiles creados al primer uso
    p = prop(api, a).json()
    assert p["estado"] == "propuesto" and p["modelo_embedding"] == "hashing-test"
    assert len(p["opciones"]) == 3 and p["opciones"][0]["puntuacion"] >= p["opciones"][1]["puntuacion"]
    assert p["puede_decidir"] is True
    if p["propuesta"]:
        assert p["confianza_baja"] is False and 0 <= p["propuesta"]["puntuacion"] <= 100
    else:  # «revísala»: el margen entre el 1.º y el 2.º es menor que MARGEN_MINIMO
        assert p["confianza_baja"] is True and p["alternativa"]


def test_revisala_obliga_a_elegir(api, informe, monkeypatch):
    monkeypatch.setenv("MARGEN_MINIMO", "1")  # ningún margen llega: siempre «revísala»
    config.cache_clear()
    from conftest import exportar
    a = exportar(api, informe["id"], "docx")
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["cmas"]})
    assert r.status_code == 201
    p = prop(api, a).json()
    assert p["propuesta"] is None and p["confianza_baja"] is True and p["alternativa"]["departamento"]
    r = api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar")
    assert r.status_code == 422 and "departamento_id" in r.json()["campos"]
    r = api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 1})
    assert r.json()["estado"] == "corregido" and r.json()["departamento_final"]["codigo"] == "explotacio"


def test_confirmar_corregir_y_clasificar(api, lote, sql):
    a1, a2, _ = lote["archivos"]
    nv = api.como("nvalls")
    r = nv.post(f"/archivos/{a1}/departamento-propuesto/confirmar", {"departamento_id": 1})
    assert r.status_code == 200 and r.json()["estado"] in ("confirmado", "corregido")
    assert r.json()["confirmado_por"]["nombre"] == "Núria Valls"
    # La regla de Izan clasifica el archivo
    assert sql("select departamento_id, estado_clasificacion::text from cat.archivo where id = %s", (a1,)) == [(1, "clasificado")]
    # Ya decidido: no se vuelve a decidir sin «Desfés»
    assert nv.post(f"/archivos/{a1}/departamento-propuesto/confirmar", {"departamento_id": 2}).status_code == 409
    # Aprende: el perfil de Explotació ya cuenta esta muestra
    assert sql("select n_muestras from cat.departamento_perfil where departamento_id = 1") == [(1,)]
    p2 = prop(api, a2).json()
    otro = next(o["departamento"]["id"] for o in p2["opciones"] if p2["propuesta"] is None
                or o["departamento"]["id"] != p2["propuesta"]["departamento"]["id"])
    assert nv.post(f"/archivos/{a2}/departamento-propuesto/confirmar", {"departamento_id": otro}).json()["estado"] == "corregido"


def test_solo_la_redactora_del_lote(api, lote):
    a = lote["archivos"][0]
    assert api.como("cmas").post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 1}).status_code == 403
    assert prop(api, a, "cmas").json()["puede_decidir"] is False


def test_no_se_envia_sin_decidir(api, lote, sql):
    a = lote["archivos"][0]
    aprobar(api, lote, a)
    r = api.como("nvalls").post("/envios", {"lote_id": lote["id"], "archivos_ids": [a], "destinatarios_ids": [destinatario(sql)]})
    assert r.status_code == 422 and r.json()["codigo"] == "DEPARTAMENTO_SIN_DECIDIR"


def test_desfer_y_candado_tras_enviar(api, lote, sql):
    a = lote["archivos"][0]
    nv = api.como("nvalls")
    nv.post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 6})
    r = nv.post(f"/archivos/{a}/departamento-propuesto/deshacer")
    assert r.json()["estado"] == "propuesto"
    # La decisión deshecha se borra y no entrena el perfil
    assert sql("select count(*) from cat.propuesta_destino where archivo_id = %s and estado <> 'propuesto'", (a,)) == [(0,)]
    assert sql("select n_muestras from cat.departamento_perfil where departamento_id = 6") == [(0,)]
    nv.post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 6})
    aprobar(api, lote, a)
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a], "destinatarios_ids": [destinatario(sql)]}).status_code == 201
    r = nv.post(f"/archivos/{a}/departamento-propuesto/deshacer")
    assert r.status_code == 409 and r.json()["codigo"] == "PROPUESTA_YA_RESUELTA"


def test_sin_ia_se_elige_a_mano(api, informe, monkeypatch):
    monkeypatch.setenv("EMBEDDINGS", "")
    config.cache_clear()
    from conftest import exportar
    a = exportar(api, informe["id"], "pdf")
    api.como("nvalls").post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["cmas"]})
    r = prop(api, a)
    assert r.status_code == 409 and r.json()["codigo"] == "SIN_VECTORIZAR"
    r = api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 2})
    assert r.status_code == 200 and r.json()["estado"] == "corregido" and r.json()["propuesta"] is None


def test_archivo_externo_de_la_carpeta(api, sql, tmp_path):
    nv = api.como("nvalls")
    cp = nv.post("/carpetas", {"ruta": "/arxiu/nvalls"}).json()
    carpeta = config().almacen_dir / "arxiu" / "nvalls"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "acta.txt").write_text("Acta de la Junta", encoding="utf-8")
    assert nv.post(f"/carpetas/{cp['id']}/sincronizar").json()["resultado"]["nuevos"] == 1
    a = sql("select id from cat.archivo where nombre_archivo = 'acta.txt'")[0][0]
    nv.post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["cmas"]})
    assert prop(api, a).json()["codigo"] == "SIN_VECTORIZAR"
    r = nv.post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 6})
    assert r.json()["departamento_final"]["codigo"] == "direccio"
    lote = sql("select lote_id from cat.incluye where archivo_id = %s", (a,))[0][0]
    aprobar(api, {"id": lote}, a)
    assert nv.post("/envios", {"lote_id": lote, "archivos_ids": [a], "destinatarios_ids": [destinatario(sql)]}).status_code == 201


def test_reprocesar_solo_admin(api, lote):
    assert api.como("nvalls").post("/vectorizacion/reprocesar").json()["codigo"] == "SIN_PERMISO"
    r = api.como("lsoler").post("/vectorizacion/reprocesar")
    assert r.status_code == 202 and r.json()["resultado"] == {"archivos": 3, "vectorizados": 3}


def test_lista_del_lote_y_envio_preparado(api, lote):
    a1, a2, _ = lote["archivos"]
    aprobar(api, lote, a1)
    aprobar(api, lote, a2)
    assert [p["archivo_id"] for p in api.como("nvalls").get(f"/lotes/{lote['id']}/departamentos-propuestos").json()] == [a1, a2]
    prep = api.como("nvalls").get(f"/lotes/{lote['id']}/envio-preparado").json()
    assert [d["archivo_id"] for d in prep["departamentos"]] == [a1, a2]


def test_fragmento_de_archivo_subido_sin_exportacion(sql):
    """Revisión de Héctor: `fragmento` apunta a `archivo`, así que un archivo subido (OCR) también se vectoriza."""
    uid = "00000000-0000-4000-8000-000000000001"
    sql("insert into cat.carpeta (usuario_id, ruta) values (%s, '/externs')", (uid,))
    cid = sql("select id from cat.carpeta where usuario_id = %s and ruta = '/externs'", (uid,))[0][0]
    sql("insert into cat.archivo (carpeta_id, nombre_archivo, ruta, origen) values (%s, 'escaneig.pdf', '/externs/escaneig.pdf', 'externo')", (cid,))
    aid = sql("select id from cat.archivo where carpeta_id = %s", (cid,))[0][0]
    v = "[" + ",".join(["1"] + ["0"] * 1023) + "]"
    sql("insert into cat.fragmento (archivo_id, orden, tipo, texto, embedding, modelo_embedding) values (%s, 0, 'texto', 'escaneig', %s::vector, 'hashing-test')", (aid, v))
    assert sql("select count(*) from cat.fragmento where archivo_id = %s", (aid,)) == [(1,)]
    assert sql("select count(*) from cat.exportacion where archivo_id = %s", (aid,)) == [(0,)]


def test_descripcion_de_obres_no_habla_de_inversiones():
    """Sin muestras, una Obres que habla de «inversions» se quedaba los informes de Econòmic."""
    from app.vectorizacion import V
    assert V.DESCRIPCION["obres"] == V.DESCRIPCION["OBR"]
    assert "inversi" not in V.DESCRIPCION["obres"].lower()
    assert all(c in V.DESCRIPCION for c in ("explotacio", "qualitat", "economic", "energia",
                                            "obres", "direccio", "sistemes"))
