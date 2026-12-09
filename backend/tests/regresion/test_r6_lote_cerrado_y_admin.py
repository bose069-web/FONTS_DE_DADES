"""R6 · Punto 3 del mensaje de Slack del 09/12 (#informes), resuelto con el contrato (openapi.yaml):

- «Un archivo ya enviado no cambia de decisión (DECISION_BLOQUEADA)». Antes, si el lote ya estaba cerrado
  (todo decidido y lo aprobado enviado), la API respondía VALIDACION «El lot ja no està en revisió».
  Arreglado en rutas/lotes.py: primero se mira si el archivo está enviado.
- «Anular un lote sin decisiones (redactor del lote o admin)»: el admin sí puede anular el lote de otra persona.
"""
from conftest import USUARIOS


def _cerrar(api, lote):
    """Carles aprueba los dos primeros y retorna el tercero; Núria envía los aprobados → el lote se cierra."""
    a, cm = lote["archivos"], api.como("cmas")
    for x in a[:2]:
        assert cm.put(f"/lotes/{lote['id']}/archivos/{x}/decision", {"decision": "aprobado"}).status_code == 200
    r = cm.put(f"/lotes/{lote['id']}/archivos/{a[2]}/decision", {"decision": "retornado", "comentario": "Falta la comarca"})
    assert r.status_code == 200
    nv = api.como("nvalls")
    deps = nv.get("/departamentos").json()
    for x in a[:2]:
        assert nv.post(f"/archivos/{x}/departamento-propuesto/confirmar", {"departamento_id": deps[0]["id"]}).status_code == 200
    dest = nv.get("/destinatarios").json()[0]["id"]
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": a[:2], "destinatarios_ids": [dest]}).status_code == 201
    assert nv.get(f"/lotes/{lote['id']}").json()["estado"] == "cerrado"


# ---- DECISION_BLOQUEADA también con el lote cerrado --------------------------------------------

def test_archivo_enviado_en_lote_cerrado_responde_decision_bloqueada(api, lote):
    _cerrar(api, lote)
    cm = api.como("cmas")
    for body in ({"decision": "retornado", "comentario": "Massa tard"}, {"decision": "aprobado"}):
        r = cm.put(f"/lotes/{lote['id']}/archivos/{lote['archivos'][0]}/decision", body)
        assert r.status_code == 409 and r.json()["codigo"] == "DECISION_BLOQUEADA", r.text
        assert r.json()["missatge"] == "L'arxiu ja s'ha enviat: la decisió no es pot canviar."


def test_archivo_no_enviado_en_lote_cerrado_sigue_diciendo_que_no_esta_en_revision(api, lote):
    """El retornado no se ha enviado: aquí no hay candado de envío, lo que pasa es que el lote ya está cerrado."""
    _cerrar(api, lote)
    r = api.como("cmas").put(f"/lotes/{lote['id']}/archivos/{lote['archivos'][2]}/decision", {"decision": "aprobado"})
    assert r.status_code == 409 and r.json()["codigo"] == "VALIDACION"
    assert r.json()["detalle"] == "El lot ja no està en revisió."


def test_la_decision_no_cambia_en_la_bd(api, lote, sql):
    _cerrar(api, lote)
    api.como("cmas").put(f"/lotes/{lote['id']}/archivos/{lote['archivos'][0]}/decision",
                         {"decision": "retornado", "comentario": "Massa tard"})
    fila = sql("select decision::text, comentario from cat.incluye where lote_id = %s and archivo_id = %s",
               (lote["id"], lote["archivos"][0]))
    assert fila == [("aprobado", None)]


# ---- El admin puede anular (contrato: «redactor del lote o admin») --------------------------------

def test_el_admin_anula_un_lote_sin_decisiones_y_libera_los_archivos(api, lote, sql):
    r = api.como("lsoler").post(f"/lotes/{lote['id']}/anular")
    assert r.status_code == 200 and r.json()["estado"] == "anulado"
    # Los archivos vuelven a poder entrar en otro lote de Núria
    r = api.como("nvalls").post("/lotes", {"archivos_ids": lote["archivos"], "revisor_id": USUARIOS["cmas"]})
    assert r.status_code == 201, r.text
    assert sql("select accion from cat.auditoria where entidad = 'lote' and entidad_id = %s and accion = 'lote_anulado'",
               (str(lote["id"]),)), "La anulación del admin tiene que quedar en la auditoría"


def test_el_admin_no_anula_un_lote_con_decisiones(api, lote):
    api.como("cmas").put(f"/lotes/{lote['id']}/archivos/{lote['archivos'][0]}/decision", {"decision": "aprobado"})
    r = api.como("lsoler").post(f"/lotes/{lote['id']}/anular")
    assert r.status_code == 409 and r.json()["codigo"] == "LOTE_CON_DECISIONES"


def test_ni_el_revisor_ni_otra_redactora_pueden_anular(api, lote):
    assert api.como("cmas").post(f"/lotes/{lote['id']}/anular").json()["codigo"] == "SIN_PERMISO"
    assert api.como("aroig").post(f"/lotes/{lote['id']}/anular").status_code == 404  # la RLS ni se lo deja ver
