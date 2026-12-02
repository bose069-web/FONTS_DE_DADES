"""B5 · Revisión y envío: las reglas de 03 §3."""
from conftest import USUARIOS, exportar


def decidir(api, lote_id, archivo_id, decision, comentario=None, quien="cmas"):
    return api.como(quien).put(f"/lotes/{lote_id}/archivos/{archivo_id}/decision", {"decision": decision, "comentario": comentario})


def confirmar_departamento(api, archivo_id, dep=1):
    r = api.como("nvalls").post(f"/archivos/{archivo_id}/departamento-propuesto/confirmar", {"departamento_id": dep})
    assert r.status_code == 200, r.text


def destinatario(sql, tipo="direccion"):
    return sql("select id from cat.destinatario where tipo = %s", (tipo,))[0][0]


# ---- Crear lote -------------------------------------------------------------

def test_crear_lote(api, lote, sql):
    l = api.como("nvalls").get(f"/lotes/{lote['id']}").json()
    assert l["codigo"].startswith("L-") and l["codigo"].endswith("-001")
    assert l["estado"] == "en_revision" and l["progreso"]["pendientes"] == 3
    assert all(i["archivo"]["estado"] == "en_revision" for i in l["items"])
    assert api.como("nvalls").get(f"/informes/{lote['informe_id']}").json()["estado"] == "en_revision"
    # El revisor recibe el aviso en Missatgeria
    assert sql("select count(*) from cat.mensaje_receptor where usuario_id = %s", (USUARIOS["cmas"],)) == [(1,)]
    assert api.como("cmas").get(f"/lotes/{lote['id']}").json()["puede_decidir"] is True


def test_no_puedes_revisarte_a_ti_mismo_y_el_revisor_necesita_el_rol(api, informe):
    a = exportar(api, informe["id"])
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["nvalls"]})
    assert r.json()["codigo"] == "REVISOR_ES_REDACTOR"
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["aroig"]})
    assert r.json()["codigo"] == "REVISOR_SIN_ROL"


def test_regla2_un_archivo_no_puede_estar_en_dos_lotes(api, lote):
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [lote["archivos"][0]], "revisor_id": USUARIOS["jpuig"]})
    assert r.status_code == 409 and r.json()["codigo"] == "ARCHIVO_EN_OTRO_LOTE"


def test_solo_archivos_propios(api, lote):
    r = api.como("jpuig").post("/lotes", {"archivos_ids": [lote["archivos"][0]], "revisor_id": USUARIOS["cmas"]})
    assert r.status_code == 404


# ---- Decisiones ---------------------------------------------------------------

def test_regla3_retornar_exige_comentario_y_avisa_a_la_redactora(api, lote, sql):
    a = lote["archivos"][0]
    r = decidir(api, lote["id"], a, "retornado", "   ")
    assert r.status_code == 422 and r.json()["codigo"] == "COMENTARIO_OBLIGATORIO"
    assert r.json()["missatge"] == "Escriu un comentari per poder retornar l'arxiu."
    r = decidir(api, lote["id"], a, "retornado", "Falta la incidència de Reus")
    assert r.status_code == 200
    item = next(i for i in r.json()["items"] if i["archivo"]["id"] == a)
    assert item["decision"] == "retornado" and item["comentario"] == "Falta la incidència de Reus"
    assert sql("""select m.cuerpo from cat.mensaje m join cat.mensaje_receptor r on r.mensaje_id = m.id
                  where r.usuario_id = %s""", (USUARIOS["nvalls"],)) == [("Falta la incidència de Reus",)]


def test_regla4_solo_el_revisor_decide_y_la_redactora_solo_lee(api, lote):
    r = decidir(api, lote["id"], lote["archivos"][0], "aprobado", quien="nvalls")
    assert r.json()["codigo"] == "SIN_PERMISO"
    assert api.como("nvalls").get(f"/lotes/{lote['id']}").json()["puede_decidir"] is False
    # Otro revisor ni siquiera ve el lote (RLS)
    assert decidir(api, lote["id"], lote["archivos"][0], "aprobado", quien="jpuig").json()["codigo"] == "NO_ENCONTRADO"


def test_anular_con_decisiones_no(api, lote):
    decidir(api, lote["id"], lote["archivos"][0], "aprobado")
    r = api.como("nvalls").post(f"/lotes/{lote['id']}/anular")
    assert r.status_code == 409 and r.json()["codigo"] == "LOTE_CON_DECISIONES"


def test_anular_sin_decisiones_libera_los_archivos(api, lote):
    assert api.como("nvalls").post(f"/lotes/{lote['id']}/anular").json()["estado"] == "anulado"
    r = api.como("nvalls").post("/lotes", {"archivos_ids": lote["archivos"], "revisor_id": USUARIOS["jpuig"]})
    assert r.status_code == 201 and r.json()["codigo"].endswith("-002")


# ---- Envío ------------------------------------------------------------------

def test_regla5_envio_completo(api, lote, sql):
    a1, a2, a3 = lote["archivos"]
    decidir(api, lote["id"], a1, "aprobado")
    decidir(api, lote["id"], a2, "aprobado")
    decidir(api, lote["id"], a3, "retornado", "Revisa el format")

    prep = api.como("nvalls").get(f"/lotes/{lote['id']}/envio-preparado").json()
    assert [a["id"] for a in prep["archivos"]] == [a1, a2]
    assert {d["tipo"] for d in prep["destinatarios_sugeridos"]} == {"direccion", "consorciado"}

    d = destinatario(sql)
    nv = api.como("nvalls")
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [], "destinatarios_ids": [d]}).json()["codigo"] == "ENVIO_VACIO"
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": []}).json()["codigo"] == "ENVIO_VACIO"
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a3], "destinatarios_ids": [d]}).json()["codigo"] == "ARCHIVO_NO_APROBADO"
    # Sin departamento decidido no sale (vectorización)
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": [d]}).json()["codigo"] == "DEPARTAMENTO_SIN_DECIDIR"
    # El revisor no prepara el envío
    confirmar_departamento(api, a1)
    assert api.como("cmas").post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": [d]}).json()["codigo"] == "SIN_PERMISO"

    r = nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": [d, destinatario(sql, "consorciado")]})
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["codigo"].startswith("E-") and len(e["destinatarios"]) == 2 and e["destinatarios"][0]["estado"] == "enviado"
    # No se envía dos veces
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": [d]}).json()["codigo"] == "ARCHIVO_NO_APROBADO"
    # Candado: la decisión ya no cambia
    r = decidir(api, lote["id"], a1, "retornado", "M'he equivocat")
    assert r.status_code == 409 and r.json()["codigo"] == "DECISION_BLOQUEADA"
    # Historial
    env = nv.get("/envios").json()
    assert len(env) == 1 and [a["id"] for a in env[0]["archivos"]] == [a1]
    assert nv.get(f"/envios/{e['id']}").json()["codigo"] == e["codigo"]
    assert nv.get(f"/lotes/{lote['id']}").json()["estado"] == "en_revision"  # a2 aprobado sin enviar

    confirmar_departamento(api, a2, 2)
    nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a2], "destinatarios_ids": [d]})
    l = nv.get(f"/lotes/{lote['id']}").json()
    assert l["estado"] == "cerrado" and l["progreso"]["enviados"] == 2 and l["enviables"] == 0
    assert nv.get(f"/informes/{lote['informe_id']}").json()["estado"] in ("enviado", "retornado")


# ---- Destinatarios (regla 7) ------------------------------------------------

def test_regla7_destinatarios(api, lote, sql):
    adm = api.como("lsoler")
    nuevo = adm.post("/destinatarios", {"nombre": "Ajuntament de Valls", "tipo": "consorciado", "email": "valls@cat.example"})
    assert nuevo.status_code == 201
    assert adm.post("/destinatarios", {"nombre": "Repe", "tipo": "otro", "email": "VALLS@cat.example"}).json()["codigo"] == "EMAIL_REPETIDO"
    assert api.como("nvalls").post("/destinatarios", {"nombre": "X", "tipo": "otro", "email": "x@cat.example"}).json()["codigo"] == "SIN_PERMISO"
    assert adm.delete(f"/destinatarios/{nuevo.json()['id']}").status_code == 204

    a1 = lote["archivos"][0]
    decidir(api, lote["id"], a1, "aprobado")
    confirmar_departamento(api, a1)
    d = destinatario(sql)
    api.como("nvalls").post("/envios", {"lote_id": lote["id"], "archivos_ids": [a1], "destinatarios_ids": [d]})
    r = adm.delete(f"/destinatarios/{d}")
    assert r.status_code == 409 and r.json()["codigo"] == "DESTINATARIO_CON_ENVIOS"
    assert adm.patch(f"/destinatarios/{d}", {"activo": False}).json()["activo"] is False
    assert next(x for x in adm.get("/destinatarios").json() if x["id"] == d)["num_envios"] == 1


def test_un_archivo_retornado_se_puede_revisar_en_otro_lote(api, lote):
    a = lote["archivos"][0]
    decidir(api, lote["id"], a, "retornado", "Falta la incidència de Reus")
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [a], "revisor_id": USUARIOS["cmas"], "mensaje": "Nova versió"})
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert nuevo["items"][0]["archivo"]["estado"] == "en_revision" and nuevo["items"][0]["archivo"]["lote"]["id"] == nuevo["id"]
    # El lote original lo sigue mostrando como retornado (historial)
    viejo = api.como("nvalls").get(f"/lotes/{lote['id']}").json()
    assert next(i for i in viejo["items"] if i["archivo"]["id"] == a)["decision"] == "retornado"
    # Uno aprobado (no retornado) sigue sin poder ir a otro lote
    decidir(api, lote["id"], lote["archivos"][1], "aprobado")
    r = api.como("nvalls").post("/lotes", {"archivos_ids": [lote["archivos"][1]], "revisor_id": USUARIOS["cmas"]})
    assert r.json()["codigo"] == "ARCHIVO_EN_OTRO_LOTE"
