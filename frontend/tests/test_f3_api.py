"""F3 · Maqueta conectada a la API (servidor_dev.py + Postgres de tests): las acciones que van por api.js.

Cada test arranca el servidor con una base limpia, prepara los datos con la API y hace la acción
desde la pantalla, como una persona. Después comprueba en la API que ha pasado de verdad.
"""
import pytest

from comun_front import LOGINS, PANTALLAS, UUID, comprobar, entrar_api

OCTUBRE = {"periodo_inicio": "2026-10-01", "periodo_fin": "2026-10-31"}


def _lote_de_nuria(servidor, formatos=("pdf", "xlsx", "docx")):
    """Núria: informe de octubre, exportaciones y lote para Carles. Devuelve (lote, ids de archivo)."""
    nv = servidor.api("nvalls")
    sub = next(p["id"] for p in nv.get("/plantillas").json() if p["codigo"] == "subministrament")
    inf = nv.post("/informes", json={"plantilla_id": sub, "parametros": OCTUBRE}).json()
    ids = [nv.post(f"/informes/{inf['id']}/exportaciones", json={"formato": f}).json()["archivo_id"] for f in formatos]
    lote = nv.post("/lotes", json={"archivos_ids": ids, "revisor_id": UUID["cmas"], "mensaje": "Per revisar"}).json()
    return lote, ids


def _espera_api(p):
    """Espera a que api.js acabe la llamada en curso (pone el cursor en «progress» mientras tanto)."""
    p.wait_for_function("() => document.body.style.cursor === ''")
    p.wait_for_timeout(100)


def test_acceso_y_carga_inicial(conectada):
    entrar_api(conectada, "nvalls")
    assert "Connectat a l'API" in conectada.locator(".side").inner_text()
    assert ", Núria." in conectada.locator("#view").inner_text()
    # Sin datos todavía: ni archivos ni lotes
    conectada.ir("#archivos")
    assert conectada.evaluate("ARCHIVOS.length") == 0


def test_usuario_que_no_existe(conectada):
    conectada.goto(conectada.servidor.base + "/")
    conectada.wait_for_selector("#lg")
    assert conectada.locator("#lp").is_hidden(), "En modo dev no se pide contraseña"
    conectada.fill("#lu", "nadie")
    conectada.locator("#lg button[type=submit]").click()
    conectada.wait_for_selector("#le:not([hidden])")
    assert "no existeix" in conectada.locator("#le").inner_text()
    conectada.errores[:] = [e for e in conectada.errores if "404" not in e]  # el 404 de /dev/token es esperado


@pytest.mark.parametrize("login", sorted(LOGINS))
def test_todas_las_pantallas_con_datos_de_la_api(conectada, login):
    _lote_de_nuria(conectada.servidor)
    entrar_api(conectada, login)
    estructura = {}
    for h in PANTALLAS[login]:
        if h in ("#informe/1",):  # los informes de la pantalla todavía son de la maqueta
            continue
        conectada.ir(h)
        assert conectada.locator("#view").inner_text().strip(), f"{login} {h}: pantalla vacía"
        estructura[h] = conectada.estructura()
    comprobar(f"f3_api_{login}", estructura)


def test_revisor_aprueba_y_retorna(conectada):
    srv = conectada.servidor
    lote, ids = _lote_de_nuria(srv)
    entrar_api(conectada, "cmas")
    conectada.ir(f"#lote/{lote['id']}")

    conectada.locator(f"[data-ap='{ids[0]}']").click()
    _espera_api(conectada)
    # Retornar sin comentario no deja; con comentario sí
    conectada.locator(f"[data-rt='{ids[2]}']").click()
    conectada.locator("#dlg #ok").click()
    assert conectada.locator("#dlg #ce").is_visible()
    conectada.fill("#dlg #cm", "Falta la comarca")
    conectada.locator("#dlg #ok").click()
    _espera_api(conectada)

    items = {it["archivo"]["id"]: it for it in srv.api("cmas").get(f"/lotes/{lote['id']}").json()["items"]}
    assert items[ids[0]]["decision"] == "aprobado"
    assert items[ids[1]]["decision"] == "pendiente"
    assert (items[ids[2]]["decision"], items[ids[2]]["comentario"]) == ("retornado", "Falta la comarca")
    # La pantalla enseña lo mismo que la API
    assert conectada.locator(f"[data-ap='{ids[0]}']").get_attribute("aria-pressed") == "true"
    assert conectada.locator(f"[data-rt='{ids[2]}']").get_attribute("aria-pressed") == "true"


def test_redactora_vuelve_a_revisar_un_retornado(conectada):
    """Opción 2: el retornado sale del lote y se revisa en uno nuevo, con el mismo revisor."""
    srv = conectada.servidor
    lote, ids = _lote_de_nuria(srv)
    srv.api("cmas").put(f"/lotes/{lote['id']}/archivos/{ids[2]}/decision",
                        json={"decision": "retornado", "comentario": "Falta la comarca"}).raise_for_status()
    entrar_api(conectada, "nvalls")
    conectada.ir(f"#lote/{lote['id']}")
    conectada.locator(f"[data-rerev='{ids[2]}']").click()
    rv = conectada.locator("#dlg #rv")
    assert rv.locator("option:checked").inner_text().startswith("Carles Mas")
    assert lote["codigo"] in conectada.locator("#dlg #mm").input_value()
    conectada.locator("#dlg #ok").click()
    _espera_api(conectada)

    lotes = srv.api("nvalls").get("/lotes").json()
    assert len(lotes) == 2
    nuevo = next(l for l in lotes if l["id"] != lote["id"])
    det = srv.api("nvalls").get(f"/lotes/{nuevo['id']}").json()
    assert [it["archivo"]["id"] for it in det["items"]] == [ids[2]]
    assert det["revisor"]["id"] == UUID["cmas"]
    assert conectada.url.endswith(f"#lote/{nuevo['id']}")


def test_enviar_con_departamento_propuesto(conectada):
    srv = conectada.servidor
    lote, ids = _lote_de_nuria(srv, ("pdf", "xlsx"))
    cm = srv.api("cmas")
    for a in ids:
        cm.put(f"/lotes/{lote['id']}/archivos/{a}/decision", json={"decision": "aprobado"}).raise_for_status()
    entrar_api(conectada, "nvalls")
    conectada.ir(f"#lote/{lote['id']}")
    conectada.locator("#env").click()
    dlg = conectada.locator("#dlg")
    dlg.wait_for()
    # Sin destinatario no deja
    dlg.locator("#ok").click()
    assert dlg.locator("#ee").is_visible()
    # Departamento: «Confirma» si hay propuesta; si está en blanco, «Canvia» y se elige a mano
    for a in ids:
        if dlg.locator(f"[data-rok='{a}']").count():
            dlg.locator(f"[data-rok='{a}']").click()
        else:
            dlg.locator(f"[data-rchg='{a}']").click()
            sel = dlg.locator(f"#rsel{a}")
            sel.select_option(index=1)
            dlg.locator(f"[data-rsave='{a}']").click()
        _espera_api(conectada)
    dlg.locator("[name=ed]").first.check()
    dlg.locator("#ok").click()
    _espera_api(conectada)

    envios = srv.api("nvalls").get("/envios").json()
    assert len(envios) == 1 and sorted(a["id"] for a in envios[0]["archivos"]) == sorted(ids)
    for a in ids:
        p = srv.api("nvalls").get(f"/archivos/{a}/departamento-propuesto").json()
        assert p["estado"] in ("confirmado", "corregido") and p["departamento_final"]


def test_admin_destinatarios(conectada):
    srv = conectada.servidor
    entrar_api(conectada, "lsoler")
    conectada.ir("#destinatarios")
    antes = len(srv.api("lsoler").get("/destinatarios").json())
    # Correo mal escrito: no se envía
    conectada.fill("#dn", "Ajuntament de Prova")
    conectada.fill("#dm", "prova@")
    conectada.locator("#fd button[type=submit]").click()
    assert conectada.locator("#de").is_visible()
    conectada.fill("#dm", "prova@cat.example")
    conectada.locator("#fd button[type=submit]").click()
    _espera_api(conectada)
    dests = srv.api("lsoler").get("/destinatarios").json()
    nuevo = next(d for d in dests if d["email"] == "prova@cat.example")
    assert len(dests) == antes + 1 and nuevo["nombre"] == "Ajuntament de Prova"

    conectada.locator(f"[data-del='{nuevo['id']}']").click()
    _espera_api(conectada)
    assert all(d["email"] != "prova@cat.example" or not d["activo"] for d in srv.api("lsoler").get("/destinatarios").json())


def test_sesion_caducada_vuelve_al_acceso(conectada):
    entrar_api(conectada, "cmas")
    conectada.evaluate("sessionStorage.setItem('fdd-api-token', 'token-que-no-vale')")
    conectada.reload()
    conectada.wait_for_selector("#lg")
    conectada.errores[:] = [e for e in conectada.errores if "401" not in e]


# ---- Punto 3 del Slack del 09/12: lote cerrado y candado de los enviados --------------------------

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


def _toast(p) -> str:
    p.wait_for_selector("#toast.on")
    return p.locator("#toast").inner_text()


def test_lote_cerrado_los_enviados_salen_bloqueados(conectada):
    srv = conectada.servidor
    lote, ids = _lote_de_nuria(srv)
    _cerrar_lote(srv, lote, ids)
    entrar_api(conectada, "cmas")
    conectada.ir(f"#lote/{lote['id']}")
    for a in ids[:2]:
        fila = conectada.locator(".ritem", has=conectada.locator(f"[data-ver='{a}']"))
        assert fila.locator(".lock").count() >= 1, "Un archivo enviado tiene que salir con el candado"
        assert fila.locator("[data-ap], [data-rt]").count() == 0, "Un archivo enviado no se puede aprobar ni retornar"


def test_revisor_con_la_pantalla_vieja_ve_que_ya_se_ha_enviado(conectada):
    """Carles tiene el lote abierto; mientras, Núria lo envía. Si Carles intenta retornar un archivo ya enviado,
    la pantalla le dice que ya se ha enviado (DECISION_BLOQUEADA), no un «Revisa les dades del formulari» genérico."""
    srv = conectada.servidor
    lote, ids = _lote_de_nuria(srv)
    entrar_api(conectada, "cmas")
    conectada.ir(f"#lote/{lote['id']}")
    conectada.locator(f"[data-ap='{ids[0]}']").wait_for()
    _cerrar_lote(srv, lote, ids)          # la pantalla de Carles aún no lo sabe

    conectada.locator(f"[data-rt='{ids[0]}']").click()
    conectada.fill("#dlg #cm", "M'he equivocat")
    conectada.locator("#dlg #ok").click()
    _espera_api(conectada)
    assert "L'arxiu ja s'ha enviat: la decisió no es pot canviar." in _toast(conectada)
    assert "ko" in conectada.locator("#toast").get_attribute("class")
    item = next(it for it in srv.api("cmas").get(f"/lotes/{lote['id']}").json()["items"] if it["archivo"]["id"] == ids[0])
    assert item["decision"] == "aprobado" and item["comentario"] is None
    conectada.errores[:] = [e for e in conectada.errores if "409" not in e]  # el 409 de la API es el esperado
