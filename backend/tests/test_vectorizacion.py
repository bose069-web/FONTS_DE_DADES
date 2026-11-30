"""Servicio de departamento propuesto: las 8 pruebas de servicio-departamento-propuesto.md."""
import math
import random

import pytest


DIM = 1024


def unit(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def lit(v):
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


@pytest.fixture
def vec(sql):
    """Vectores sintéticos: cada departamento tiene una «dirección»; los archivos se parecen a la suya."""
    rnd = random.Random(7)
    base = {d: unit([rnd.gauss(0, 1) for _ in range(DIM)]) for d in range(1, 8)}

    def cerca(dep, ruido=0.3):
        return unit([b + rnd.gauss(0, ruido / math.sqrt(DIM)) * math.sqrt(DIM) * 0.05 for b in base[dep]])

    def mezcla(d1, d2, peso=0.5):
        return unit([peso * a + (1 - peso) * b for a, b in zip(base[d1], base[d2])])

    def fragmentos(archivo_id, vector, modelo="bge-m3"):
        sql("insert into cat.fragmento (archivo_id, orden, tipo, texto, embedding, modelo_embedding) values (%s, 1, 'cuerpo', 'text', %s::vector, %s)",
            (archivo_id, lit(vector), modelo))

    def perfil(dep, n=5):
        sql("""insert into cat.departamento_perfil (departamento_id, embedding, modelo_embedding, n_muestras)
               values (%s, %s::vector, 'bge-m3', %s)""", (dep, lit(base[dep]), n))

    for d in range(1, 8):
        perfil(d)
    return type("V", (), {"cerca": staticmethod(cerca), "mezcla": staticmethod(mezcla), "frag": staticmethod(fragmentos)})


def aprobar(api, lote, archivo_id):
    api.como("cmas").put(f"/lotes/{lote['id']}/archivos/{archivo_id}/decision", {"decision": "aprobado"})


def test_1_archivo_vectorizado_tiene_propuesta(api, lote, vec):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1))
    p = api.como("nvalls").get(f"/archivos/{a}/departamento-propuesto").json()
    assert p["estado"] == "pendiente" and p["propuesta"]["departamento"]["id"] == 1
    assert 0 <= p["propuesta"]["puntuacion"] <= 100 and p["propuesta"]["puntuacion"] >= 75
    assert p["confianza_baja"] is False and p["alternativa"] is None and p["puede_decidir"] is True


def test_2_por_debajo_del_umbral_viene_segunda_opcion(api, lote, vec):
    a = lote["archivos"][0]
    vec.frag(a, vec.mezcla(2, 3, 0.5))
    p = api.como("nvalls").get(f"/archivos/{a}/departamento-propuesto").json()
    assert p["propuesta"]["puntuacion"] < 75 and p["confianza_baja"] is True
    assert {p["propuesta"]["departamento"]["id"], p["alternativa"]["departamento"]["id"]} == {2, 3}


def test_3_confirmar_y_cambiar(api, lote, vec):
    a1, a2, _ = lote["archivos"]
    vec.frag(a1, vec.cerca(1))
    vec.frag(a2, vec.cerca(1))
    nv = api.como("nvalls")
    r = nv.post(f"/archivos/{a1}/departamento-propuesto/confirmar")
    assert r.json()["estado"] == "confirmado" and r.json()["departamento_final"]["id"] == 1
    r = nv.post(f"/archivos/{a2}/departamento-propuesto/confirmar", {"departamento_id": 4})
    assert r.json()["estado"] == "cambiado" and r.json()["departamento_final"]["id"] == 4
    assert r.json()["confirmado_por"]["nombre"] == "Núria Valls"


def test_4_solo_la_redactora_del_lote(api, lote, vec):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1))
    assert api.como("cmas").post(f"/archivos/{a}/departamento-propuesto/confirmar").status_code == 403
    assert api.como("cmas").get(f"/archivos/{a}/departamento-propuesto").json()["puede_decidir"] is False


def test_5_no_se_envia_con_departamento_pendiente(api, lote, vec, sql):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1))
    aprobar(api, lote, a)
    d = sql("select id from cat.destinatario limit 1")[0][0]
    r = api.como("nvalls").post("/envios", {"lote_id": lote["id"], "archivos_ids": [a], "destinatarios_ids": [d]})
    assert r.status_code == 422 and r.json()["codigo"] == "DEPARTAMENTO_SIN_DECIDIR"


def test_6_deshacer_si_no_enviado_y_no_despues(api, lote, vec, sql):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1))
    nv = api.como("nvalls")
    nv.post(f"/archivos/{a}/departamento-propuesto/confirmar")
    assert nv.post(f"/archivos/{a}/departamento-propuesto/deshacer").json()["estado"] == "pendiente"
    nv.post(f"/archivos/{a}/departamento-propuesto/confirmar")
    aprobar(api, lote, a)
    d = sql("select id from cat.destinatario limit 1")[0][0]
    assert nv.post("/envios", {"lote_id": lote["id"], "archivos_ids": [a], "destinatarios_ids": [d]}).status_code == 201
    r = nv.post(f"/archivos/{a}/departamento-propuesto/deshacer")
    assert r.status_code == 409 and r.json()["codigo"] == "PROPUESTA_YA_RESUELTA"


def test_7_el_perfil_aprende_de_las_decisiones(api, lote, vec, sql):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1))
    api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 6})
    # Perfil de Direcció recalculado con las decisiones (1 archivo); deshacer lo deja sin muestras
    assert sql("select n_muestras from cat.departamento_perfil where departamento_id = 6") == [(1,)]
    api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/deshacer")
    assert sql("select count(*) from cat.departamento_perfil where departamento_id = 6") == [(0,)]


def test_8_sin_vectorizar_y_eleccion_manual(api, lote, vec):
    a = lote["archivos"][0]
    r = api.como("nvalls").get(f"/archivos/{a}/departamento-propuesto")
    assert r.status_code == 409 and r.json()["codigo"] == "SIN_VECTORIZAR"
    assert api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar").status_code == 409
    r = api.como("nvalls").post(f"/archivos/{a}/departamento-propuesto/confirmar", {"departamento_id": 2})
    assert r.status_code == 200 and r.json()["estado"] == "cambiado" and r.json()["propuesta"] is None


def test_otro_modelo_no_cuenta_y_reprocesar(api, lote, vec):
    a = lote["archivos"][0]
    vec.frag(a, vec.cerca(1), modelo="nomic-embed-text")
    assert api.como("nvalls").get(f"/archivos/{a}/departamento-propuesto").json()["codigo"] == "SIN_VECTORIZAR"
    assert api.como("nvalls").post("/vectorizacion/reprocesar").json()["codigo"] == "SIN_PERMISO"
    r = api.como("lsoler").post("/vectorizacion/reprocesar", {"recalcular_perfiles": False})
    assert r.status_code == 202 and r.json()["estado"] == "completada"


def test_lista_del_lote(api, lote, vec):
    a1, a2, _ = lote["archivos"]
    vec.frag(a1, vec.cerca(3))
    aprobar(api, lote, a1)
    aprobar(api, lote, a2)  # sin vector: no sale en la lista, sí en envio-preparado
    assert [p["archivo_id"] for p in api.como("nvalls").get(f"/lotes/{lote['id']}/departamentos-propuestos").json()] == [a1]
    prep = api.como("nvalls").get(f"/lotes/{lote['id']}/envio-preparado").json()
    assert [d["archivo_id"] for d in prep["departamentos"]] == [a1, a2] and prep["departamentos"][1]["propuesta"] is None


def test_fragmento_de_archivo_subido_sin_exportacion(sql, vec):
    """Revisión de la v1.1: `fragmento` apunta a `archivo`, así que un archivo subido (OCR) también se vectoriza."""
    uid = "00000000-0000-4000-8000-000000000001"
    sql("insert into cat.carpeta (usuario_id, ruta) values (%s, '/externs')", (uid,))
    cid = sql("select id from cat.carpeta where usuario_id = %s and ruta = '/externs'", (uid,))[0][0]
    sql("insert into cat.archivo (carpeta_id, nombre_archivo, ruta, origen) values (%s, 'escaneig.pdf', '/externs/escaneig.pdf', 'externo')", (cid,))
    aid = sql("select id from cat.archivo where carpeta_id = %s", (cid,))[0][0]
    vec.frag(aid, vec.cerca(1))
    assert sql("select count(*) from cat.fragmento where archivo_id = %s", (aid,)) == [(1,)]
    assert sql("select count(*) from cat.exportacion where archivo_id = %s", (aid,)) == [(0,)]
