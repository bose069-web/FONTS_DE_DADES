"""S3 · Selenium: la maqueta conectada a la API (servidor_dev.py + Postgres de tests).

Los mismos casos que test_f3_api.py (Playwright), con Selenium WebDriver. Cada test arranca el servidor con
una base limpia, prepara los datos con la API, hace la acción en la pantalla y comprueba en la API que ha pasado.
Incluye el punto 3 del Slack del 09/12: lote cerrado y candado de los archivos enviados.
"""
import pytest
from selenium.webdriver.support.ui import Select

from comun_front import LOGINS, PANTALLAS, UUID

OCTUBRE = {"periodo_inicio": "2026-10-01", "periodo_fin": "2026-10-31"}


def _lote_de_nuria(srv, formatos=("pdf", "xlsx", "docx")):
    nv = srv.api("nvalls")
    sub = next(p["id"] for p in nv.get("/plantillas").json() if p["codigo"] == "subministrament")
    inf = nv.post("/informes", json={"plantilla_id": sub, "parametros": OCTUBRE}).json()
    ids = [nv.post(f"/informes/{inf['id']}/exportaciones", json={"formato": f}).json()["archivo_id"] for f in formatos]
    lote = nv.post("/lotes", json={"archivos_ids": ids, "revisor_id": UUID["cmas"], "mensaje": "Per revisar"}).json()
    return lote, ids


def _cerrar_lote(srv, lote, ids):
    """Carles aprueba PDF y Excel y retorna el Word; Núria envía los aprobados → el lote queda cerrado."""
    cm, nv = srv.api("cmas"), srv.api("nvalls")
    for a in ids[:2]:
        cm.put(f"/lotes/{lote['id']}/archivos/{a}/decision", json={"decision": "aprobado"}).raise_for_status()
    cm.put(f"/lotes/{lote['id']}/archivos/{ids[2]}/decision",
           json={"decision": "retornado", "comentario": "Falta la comarca"}).raise_for_status()
    dep = nv.get("/departamentos").json()[0]["id"]
    for a in ids[:2]:
        nv.post(f"/archivos/{a}/departamento-propuesto/confirmar", json={"departamento_id": dep}).raise_for_status()
    dest = nv.get("/destinatarios").json()[0]["id"]
    nv.post("/envios", json={"lote_id": lote["id"], "archivos_ids": ids[:2], "destinatarios_ids": [dest]}).raise_for_status()
    assert nv.get(f"/lotes/{lote['id']}").json()["estado"] == "cerrado"


# ---- Acceso -------------------------------------------------------------------------------------

def test_acceso_y_carga_inicial(web):
    web.entrar("nvalls")
    assert "Connectat a l'API" in web.css(".side").text
    assert ", Núria." in web.css("#view").text
    web.ir("#archivos")
    assert web.js("return ARCHIVOS.length") == 0


def test_usuario_que_no_existe(web):
    web.ignorar.append("404")  # el 404 de /v1/dev/token es el esperado
    web.d.get(web.servidor.base + "/")
    web.visible("#lg")
    assert not web.css("#lp").is_displayed(), "En modo dev no se pide contraseña"
    web.escribe("#lu", "nadie")
    web.clic("#lg button[type=submit]")
    assert "no existeix" in web.visible("#le").text


@pytest.mark.parametrize("login", sorted(LOGINS))
def test_todas_las_pantallas_con_datos_de_la_api(web, login):
    _lote_de_nuria(web.servidor)
    web.entrar(login)
    for h in PANTALLAS[login]:
        if h == "#informe/1":  # los informes de la pantalla todavía son de la maqueta
            continue
        web.ir(h)
        assert web.css("#view").text.strip(), f"{login} {h}: pantalla vacía"


def test_sesion_caducada_vuelve_al_acceso(web):
    web.ignorar.append("401")
    web.entrar("cmas")
    web.js("sessionStorage.setItem('fdd-api-token', 'token-que-no-vale')")
    web.d.refresh()
    web.visible("#lg")


# ---- Lotes --------------------------------------------------------------------------------------

def test_revisor_aprueba_y_retorna(web):
    srv = web.servidor
    lote, ids = _lote_de_nuria(srv)
    web.entrar("cmas")
    web.ir(f"#lote/{lote['id']}")

    web.clic(f"[data-ap='{ids[0]}']")
    web.espera_api()
    web.clic(f"[data-rt='{ids[2]}']")
    web.clic("#dlg #ok")
    assert web.visible("#dlg #ce").is_displayed(), "Retornar sin comentario no se puede"
    web.escribe("#dlg #cm", "Falta la comarca")
    web.clic("#dlg #ok")
    web.espera_api()

    items = {it["archivo"]["id"]: it for it in srv.api("cmas").get(f"/lotes/{lote['id']}").json()["items"]}
    assert items[ids[0]]["decision"] == "aprobado"
    assert items[ids[1]]["decision"] == "pendiente"
    assert (items[ids[2]]["decision"], items[ids[2]]["comentario"]) == ("retornado", "Falta la comarca")
    assert web.css(f"[data-ap='{ids[0]}']").get_attribute("aria-pressed") == "true"
    assert web.css(f"[data-rt='{ids[2]}']").get_attribute("aria-pressed") == "true"


def test_redactora_vuelve_a_revisar_un_retornado(web):
    srv = web.servidor
    lote, ids = _lote_de_nuria(srv)
    srv.api("cmas").put(f"/lotes/{lote['id']}/archivos/{ids[2]}/decision",
                        json={"decision": "retornado", "comentario": "Falta la comarca"}).raise_for_status()
    web.entrar("nvalls")
    web.ir(f"#lote/{lote['id']}")
    web.clic(f"[data-rerev='{ids[2]}']")
    assert Select(web.visible("#dlg #rv")).first_selected_option.text.startswith("Carles Mas")
    assert lote["codigo"] in web.css("#dlg #mm").get_attribute("value")
    web.clic("#dlg #ok")
    web.espera_api()

    lotes = srv.api("nvalls").get("/lotes").json()
    assert len(lotes) == 2
    nuevo = next(l for l in lotes if l["id"] != lote["id"])
    det = srv.api("nvalls").get(f"/lotes/{nuevo['id']}").json()
    assert [it["archivo"]["id"] for it in det["items"]] == [ids[2]]
    assert det["revisor"]["id"] == UUID["cmas"]
    assert web.d.current_url.endswith(f"#lote/{nuevo['id']}")


def test_enviar_con_departamento_propuesto(web):
    srv = web.servidor
    lote, ids = _lote_de_nuria(srv, ("pdf", "xlsx"))
    for a in ids:
        srv.api("cmas").put(f"/lotes/{lote['id']}/archivos/{a}/decision", json={"decision": "aprobado"}).raise_for_status()
    web.entrar("nvalls")
    web.ir(f"#lote/{lote['id']}")
    web.clic("#env")
    web.clic("#dlg #ok")
    assert web.visible("#dlg #ee").is_displayed(), "Sin destinatario no deja enviar"
    for a in ids:
        if web.todos(f"#dlg [data-rok='{a}']"):
            web.clic(f"#dlg [data-rok='{a}']")
        else:  # propuesta en blanco («revisa-la»): se elige a mano
            web.clic(f"#dlg [data-rchg='{a}']")
            Select(web.visible(f"#dlg #rsel{a}")).select_by_index(1)
            web.clic(f"#dlg [data-rsave='{a}']")
        web.espera_api()
    web.clic("#dlg [name=ed]")
    web.clic("#dlg #ok")
    web.espera_api()

    envios = srv.api("nvalls").get("/envios").json()
    assert len(envios) == 1 and sorted(a["id"] for a in envios[0]["archivos"]) == sorted(ids)
    for a in ids:
        p = srv.api("nvalls").get(f"/archivos/{a}/departamento-propuesto").json()
        assert p["estado"] in ("confirmado", "corregido") and p["departamento_final"]


def test_admin_destinatarios(web):
    srv = web.servidor
    web.entrar("lsoler")
    web.ir("#destinatarios")
    antes = len(srv.api("lsoler").get("/destinatarios").json())
    web.escribe("#dn", "Ajuntament de Prova")
    web.escribe("#dm", "prova@")
    web.clic("#fd button[type=submit]")
    assert web.visible("#de").is_displayed(), "Un correo mal escrito no se acepta"
    web.escribe("#dm", "prova@cat.example")
    web.clic("#fd button[type=submit]")
    web.espera_api()
    dests = srv.api("lsoler").get("/destinatarios").json()
    nuevo = next(d for d in dests if d["email"] == "prova@cat.example")
    assert len(dests) == antes + 1 and nuevo["nombre"] == "Ajuntament de Prova"

    web.clic(f"[data-del='{nuevo['id']}']")
    web.espera_api()
    assert all(d["email"] != "prova@cat.example" or not d["activo"] for d in srv.api("lsoler").get("/destinatarios").json())


# ---- Punto 3: lote cerrado y candado de los enviados --------------------------------------------

def test_lote_cerrado_los_enviados_salen_bloqueados(web):
    srv = web.servidor
    lote, ids = _lote_de_nuria(srv)
    _cerrar_lote(srv, lote, ids)
    web.entrar("cmas")
    web.ir(f"#lote/{lote['id']}")
    filas = {a: web.js("return document.querySelector(`[data-ver='${arguments[0]}']`).closest('.ritem').outerHTML", a)
             for a in ids[:2]}
    for a, html in filas.items():
        assert 'class="lock"' in html, f"Archivo {a} enviado sin candado"
        assert "data-ap=" not in html and "data-rt=" not in html, f"Archivo {a} enviado con botones de decisión"


def test_revisor_con_la_pantalla_vieja_ve_que_ya_se_ha_enviado(web):
    """Carles tiene el lote abierto; mientras, Núria lo envía y el lote se cierra. Si Carles intenta retornar
    un archivo ya enviado, ve «L'arxiu ja s'ha enviat…» (DECISION_BLOQUEADA), no el error genérico."""
    web.ignorar.append("409")  # el 409 de la API es el esperado
    srv = web.servidor
    lote, ids = _lote_de_nuria(srv)
    web.entrar("cmas")
    web.ir(f"#lote/{lote['id']}")
    web.visible(f"[data-ap='{ids[0]}']")
    _cerrar_lote(srv, lote, ids)          # la pantalla de Carles aún no lo sabe

    web.clic(f"[data-rt='{ids[0]}']")
    web.escribe("#dlg #cm", "M'he equivocat")
    web.clic("#dlg #ok")
    web.espera_api()
    assert "L'arxiu ja s'ha enviat: la decisió no es pot canviar." in web.toast()
    assert "ko" in web.css("#toast").get_attribute("class")
    item = next(it for it in srv.api("cmas").get(f"/lotes/{lote['id']}").json()["items"] if it["archivo"]["id"] == ids[0])
    assert item["decision"] == "aprobado" and item["comentario"] is None
