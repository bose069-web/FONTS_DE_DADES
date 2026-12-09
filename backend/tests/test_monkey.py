"""Fallos del monkey test de Izan (4/12/2026, semilla 20261204). Uno por fallo, para que no vuelvan."""
from conftest import USUARIOS, exportar


def test_1_2_ids_fuera_de_rango_dan_422(api):
    nv = api.como("nvalls")
    for url in ("/consorciados?comarca_id=714017", "/consorciados?comarca_id=-74774667",
                "/envios?lote_id=-4656858547234385101324288", "/informes/99999999999999999999"):
        r = nv.get(url)
        assert r.status_code in (404, 422), (url, r.status_code)
        assert r.json()["codigo"] in ("VALIDACION", "NO_ENCONTRADO")


def test_3_4_rutas_v1_desconocidas_dan_404_json(api):
    nv = api.como("nvalls")
    for url in ("/hilos/%F1%B9%A4%A4%C2%B7%3A/mensajes", "/tauler/personas/%F0%AA%AA%A7", "/no-existe"):
        r = nv.get(url)
        assert r.status_code == 404 and r.json()["codigo"] == "NO_ENCONTRADO", url


def test_3_4_tambien_con_el_servidor_de_desarrollo():
    from fastapi.testclient import TestClient
    from scripts.servidor_dev import app

    c = TestClient(app)
    r = c.get("/v1/hilos/%F1%B9%A4%A4%C2%B7%3A/mensajes")
    assert r.status_code == 404 and r.json()["codigo"] == "NO_ENCONTRADO"
    # El token de desarrollo sigue funcionando aunque haya una ruta /v1 genérica
    assert c.post("/v1/dev/token", json={"login": "nvalls"}).status_code == 200


def test_5_6_7_caracter_nul(api):
    nv = api.como("nvalls")
    r = nv.patch("/yo", {"preferencias": {"x": "a\u0000b"}})
    assert r.status_code == 422 and r.json()["codigo"] == "VALIDACION"
    assert nv.post("/carpetas", {"ruta": "/arxiu/a\u0000b"}).status_code == 422
    assert nv.post("/filtros", {"nombre": "\u0000"}).status_code == 422


def test_8_carpetas_fuera_del_almacen_no(api, sql):
    nv = api.como("nvalls")
    for ruta in ("\\\\srv-cat\\informes\\2026", "/arxiu/../../etc", "C:/Windows", "../fuera", "/arxiu/./x"):
        r = nv.post("/carpetas", {"ruta": ruta})
        assert r.status_code == 422 and "ruta" in r.json()["campos"], ruta
    assert nv.patch("/yo", {"ruta_archivador": "\\\\srv-cat\\x"}).status_code == 422
    assert nv.post("/carpetas", {"ruta": " arxiu//informes 2026/ "}).json()["ruta"] == "/arxiu/informes 2026"


def test_8_exportar_a_una_carpeta_mala_que_ya_estaba_en_la_base(api, informe, sql):
    sql("insert into cat.carpeta (usuario_id, ruta) values (%s, %s)", (USUARIOS["nvalls"], "\\\\srv-cat\\informes\\2026"))
    cp = sql("select id from cat.carpeta where ruta like '%%srv-cat%%'")[0][0]
    r = api.como("nvalls").post(f"/informes/{informe['id']}/exportaciones", {"formato": "pdf", "carpeta_id": cp})
    assert r.status_code == 422 and "carpeta_id" in r.json()["campos"]


def test_exportar_dos_veces_no_pisa_ni_falla(api, informe, sql, tmp_path):
    from app.config import config

    a1 = exportar(api, informe["id"], "pdf")
    # Archivo en el disco que la base no conoce (p. ej. tras restaurar la base)
    ruta = sql("select ruta from cat.archivo where id = %s", (a1,))[0][0]
    (config().almacen_dir / ruta.lstrip("/")).with_name(ruta.rsplit("/", 1)[1].replace(".pdf", "_2.pdf")).write_bytes(b"viejo")
    a2 = exportar(api, informe["id"], "pdf")
    a3 = exportar(api, informe["id"], "pdf")
    nombres = [sql("select nombre_archivo from cat.archivo where id = %s", (a,))[0][0] for a in (a1, a2, a3)]
    assert nombres == ["Subministrament_2026-10_v1.pdf", "Subministrament_2026-10_v1_3.pdf", "Subministrament_2026-10_v1_4.pdf"]
    assert (config().almacen_dir / ruta.lstrip("/")).with_name("Subministrament_2026-10_v1_2.pdf").read_bytes() == b"viejo"


def test_descarga_con_nombre_no_ascii(api, sql):
    from app.config import config

    nv = api.como("nvalls")
    cp = nv.post("/carpetas", {"ruta": "/arxiu/nvalls"}).json()
    d = config().almacen_dir / "arxiu" / "nvalls"
    d.mkdir(parents=True, exist_ok=True)
    (d / "Memòria «2026».txt").write_text("hola", encoding="utf-8")
    nv.post(f"/carpetas/{cp['id']}/sincronizar")
    a = sql("select id from cat.archivo where nombre_archivo like 'Mem%%'")[0][0]
    r = nv.get(f"/archivos/{a}/contenido")
    assert r.status_code == 200 and r.content == "hola".encode() and "filename*=UTF-8''Mem%C3%B2ria" in r.headers["content-disposition"]


def test_error_inesperado_sale_en_catalan(api, monkeypatch):
    from app.rutas import catalogos

    def rompe(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(catalogos, "_plantilla_json", rompe)
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app, raise_server_exceptions=False)
    from conftest import token
    r = c.get("/v1/plantillas", headers={"Authorization": f"Bearer {token('nvalls')}"})
    assert r.status_code == 500 and r.json()["codigo"] == "ERROR_INTERNO" and "boom" not in r.text


def test_el_admin_no_se_deja_fuera(api, sql):
    adm = api.como("lsoler")
    yo = USUARIOS["lsoler"]
    r = adm.patch(f"/usuarios/{yo}", {"activo": False})
    assert r.status_code == 409 and "roles" in r.json()["campos"]
    assert adm.patch(f"/usuarios/{yo}", {"roles": ["redactor"]}).status_code == 409
    assert adm.get("/yo").json()["roles"] == ["admin"]
    # Con otro admin, sí se puede quitar el rol a un tercero
    adm.patch(f"/usuarios/{USUARIOS['jpuig']}", {"roles": ["redactor", "revisor", "admin"]})
    assert adm.patch(f"/usuarios/{USUARIOS['jpuig']}", {"roles": ["redactor"]}).status_code == 200


def test_no_se_quita_el_rol_con_lotes_en_marcha(api, lote):
    adm = api.como("lsoler")
    r = adm.patch(f"/usuarios/{USUARIOS['nvalls']}", {"roles": ["revisor"]})
    assert r.status_code == 409 and "redactor" in r.json()["campos"]["roles"]
    assert adm.patch(f"/usuarios/{USUARIOS['cmas']}", {"activo": False}).status_code == 409
    assert adm.patch(f"/usuarios/{USUARIOS['aroig']}", {"roles": ["revisor"]}).status_code == 200
