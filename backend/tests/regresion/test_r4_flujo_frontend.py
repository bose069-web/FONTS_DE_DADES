"""R4 · El recorrido completo tal como lo hace el frontend (frontend/api.js), contra el servidor de desarrollo.

1. Cada usuario de demo entra con POST /v1/dev/token y hace la carga inicial de api.js (`carrega()`).
2. Núria guarda un informe y lo envía a revisión («Envia a revisió»: informe → PDF → lote).
3. Carles aprueba uno y retorna otro con comentario; el retornado sale del lote (opción 2) y vuelve en un lote nuevo.
4. Núria confirma/cambia el departamento propuesto y lo envía; el archivo enviado queda bloqueado.

Además comprueba que cada respuesta trae los campos que api.js lee: si el backend renombra uno,
la pantalla se queda en blanco sin ningún error de la API, y este test lo dice.
"""
import logging

import pytest

from conftest import OCTUBRE, USUARIOS, sub
from snapshots import comprobar

# Campos que lee api.js de cada respuesta (ver usuaris(), arxiu(), proposta() y carrega())
CAMPOS_FRONT = {
    "/yo": ["id", "nombre", "roles"],
    "/usuarios[]": ["id", "nombre", "roles"],  # email solo lo ve el admin; api.js tira del nombre si no está
    "/departamentos[]": ["id", "nombre"],
    "/comarcas[]": ["id", "nombre", "codigo"],
    "/plantillas[]": ["id", "nombre", "codigo", "departamento"],
    "/destinatarios[]": ["id", "nombre", "tipo", "email", "activo"],
    "/archivos[]": ["id", "nombre_archivo", "periodo", "comarca", "tipo_documento"],
    "/lotes[]": ["id", "estado"],
    "/lotes/{id}": ["id", "codigo", "redactor.id", "revisor.id", "creado_en", "mensaje", "items"],
    "/lotes/{id}.items[]": ["archivo.id", "decision", "comentario", "decidido_en", "anadido_en", "enviado"],
    "/envios[]": ["id", "codigo", "lote.id", "archivos", "destinatarios", "fecha"],
    "/envios[].destinatarios[]": ["destinatario.id"],
    "propuesta": ["archivo_id", "estado", "departamento_final", "propuesta", "alternativa", "confianza_baja",
                  "confirmado_por", "confirmado_en"],
    "propuesta.propuesta": ["departamento.nombre", "puntuacion"],
}


def _tiene(obj: dict, ruta: str) -> bool:
    for parte in ruta.split("."):
        if not isinstance(obj, dict) or parte not in obj:
            return False
        obj = obj[parte]
    return True


def _campos(nombre: str, obj):
    faltan = [c for c in CAMPOS_FRONT[nombre] if not _tiene(obj, c)]
    assert not faltan, f"{nombre}: faltan {faltan}, que api.js necesita"


class Front:
    """Imita las llamadas de api.js: token de /v1/dev/token y cabecera Bearer."""

    def __init__(self, client, login):
        r = client.post("/v1/dev/token", json={"login": login})
        assert r.status_code == 200, r.text
        self.c, self.h = client, {"Authorization": f"Bearer {r.json()['access_token']}"}

    def __call__(self, metodo, ruta, body=None, ok=True):
        r = self.c.request(metodo, "/v1" + ruta, headers=self.h, json=body)
        if ok:
            assert r.status_code < 300, f"{metodo} {ruta} → {r.status_code} {r.text}"
            return r.json() if r.status_code != 204 else None
        return r

    def carrega(self) -> dict:
        """Las nueve llamadas en paralelo con las que arranca api.js."""
        out = {k: self("GET", "/" + k) for k in
               ("yo", "usuarios", "departamentos", "comarcas", "plantillas", "destinatarios", "archivos", "lotes", "envios")}
        out["lotes_det"] = [self("GET", f"/lotes/{l['id']}") for l in out["lotes"] if l["estado"] != "anulado"]
        return out


@pytest.fixture
def cliente():
    from fastapi.testclient import TestClient
    from scripts.servidor_dev import app

    with TestClient(app) as c:
        yield c


def test_el_servidor_dev_sirve_el_frontend(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "<script src=\"api.js\"></script>" in r.text
    for f in ("config.js", "api.js"):
        assert cliente.get("/" + f).status_code == 200
    assert cliente.post("/v1/dev/token", json={"login": "nadie"}).status_code == 404


@pytest.mark.parametrize("login", sorted(USUARIOS))
def test_carga_inicial_de_cada_usuario(cliente, login):
    """Si alguna de estas llamadas falla, api.js no puede arrancar y el usuario no ve nada."""
    d = Front(cliente, login).carrega()
    _campos("/yo", d["yo"])
    for clave in ("usuarios", "departamentos", "comarcas", "plantillas", "destinatarios", "archivos", "lotes"):
        for x in d[clave]:
            _campos(f"/{clave}[]", x)
    comprobar(f"r4_carga_{login}", {
        "yo": {k: d["yo"].get(k) for k in ("id", "nombre", "email", "roles", "departamento_id")},
        "usuarios": sorted(f"{u['nombre']} {sorted(u['roles'])}" for u in d["usuarios"]),
        "departamentos": [x["nombre"] for x in d["departamentos"]],
        "plantillas": [f"{p['codigo']} · {p['nombre']}" for p in d["plantillas"]],
        "destinatarios": [f"{x['nombre']} ({x['tipo']})" for x in d["destinatarios"]],
        "cuantos": {k: len(d[k]) for k in ("archivos", "lotes", "envios")},
    })


def test_recorrido_completo(cliente, caplog, sql):
    caplog.set_level(logging.WARNING, logger="fdd.vectorizacion")
    nuria, carles = Front(cliente, "nvalls"), Front(cliente, "cmas")

    # 2 · «Envia a revisió» desde el informe: informe → PDF → lote (como desar() de api.js), y dos exportaciones más
    plantillas = nuria("GET", "/plantillas")
    sub_id = next(p["id"] for p in plantillas if p["codigo"] == "subministrament")
    assert sub_id == sub()
    inf = nuria("POST", "/informes", {"plantilla_id": sub_id, "parametros": {**OCTUBRE, "agrupacion": "comarca", "filtros": {}}})
    ids = [nuria("POST", f"/informes/{inf['id']}/exportaciones", {"formato": f})["archivo_id"] for f in ("pdf", "xlsx", "docx")]
    assert nuria("GET", f"/archivos/{ids[0]}")["nombre_archivo"] == "Subministrament_2026-10_v1.pdf"
    lote = nuria("POST", "/lotes", {"archivos_ids": ids, "revisor_id": USUARIOS["cmas"], "mensaje": "Per revisar"})
    assert not [r for r in caplog.records if r.name == "fdd.vectorizacion"], \
        f"La vectorización ha fallado en silencio: {[r.getMessage() for r in caplog.records]}"
    assert sql("select count(*) from cat.propuesta_destino")[0][0] == 3, "Cada exportación tiene que tener departamento propuesto"

    d = carles.carrega()
    det = next(l for l in d["lotes_det"] if l["id"] == lote["id"])
    _campos("/lotes/{id}", det)
    for it in det["items"]:
        _campos("/lotes/{id}.items[]", it)
    assert det["puede_decidir"] is True and {it["decision"] for it in det["items"]} == {"pendiente"}

    # 3 · Carles aprueba PDF y Excel, retorna el Word con comentario
    carles("PUT", f"/lotes/{lote['id']}/archivos/{ids[0]}/decision", {"decision": "aprobado"})
    carles("PUT", f"/lotes/{lote['id']}/archivos/{ids[1]}/decision", {"decision": "aprobado"})
    sin_coment = carles("PUT", f"/lotes/{lote['id']}/archivos/{ids[2]}/decision", {"decision": "retornado"}, ok=False)
    assert sin_coment.status_code == 422 and sin_coment.json()["codigo"] == "COMENTARIO_OBLIGATORIO"
    carles("PUT", f"/lotes/{lote['id']}/archivos/{ids[2]}/decision", {"decision": "retornado", "comentario": "Falta la comarca"})

    # El retornado sale del lote (opción 2): Núria lo vuelve a revisar en un lote nuevo («Torna-ho a revisar»)
    nuevo = nuria("POST", "/lotes", {"archivos_ids": [ids[2]], "revisor_id": USUARIOS["cmas"],
                                     "mensaje": f"Nova versió (retornat al lot {lote['codigo']})."})
    assert nuevo["codigo"] != lote["codigo"]
    viejo = nuria("GET", f"/lotes/{lote['id']}")
    assert [it["decision"] for it in viejo["items"] if it["archivo"]["id"] == ids[2]] == ["retornado"]

    # 4 · Departamento propuesto: confirmar uno y cambiar el otro (Confirma / Canvia)
    props = nuria("GET", f"/lotes/{lote['id']}/departamentos-propuestos")
    for p in props:
        _campos("propuesta", p)
        if p["propuesta"]:
            _campos("propuesta.propuesta", p["propuesta"])
    assert {p["archivo_id"] for p in props} == {ids[0], ids[1]}
    deps = nuria("GET", "/departamentos")
    por_archivo = {p["archivo_id"]: p for p in props}
    pa = por_archivo[ids[0]]
    if pa["propuesta"]:   # «Confirma» la propuesta
        p0 = nuria("POST", f"/archivos/{ids[0]}/departamento-propuesto/confirmar", {})
        assert p0["estado"] == "confirmado"
    else:                 # propuesta en blanco («revisa-la»): sin elegir no deja, y luego se elige a mano
        r = nuria("POST", f"/archivos/{ids[0]}/departamento-propuesto/confirmar", {}, ok=False)
        assert r.status_code == 422 and "departamento_id" in r.json()["campos"]
        p0 = nuria("POST", f"/archivos/{ids[0]}/departamento-propuesto/confirmar",
                   {"departamento_id": (pa["alternativa"] or pa["opciones"][0])["departamento"]["id"]})
    sugerido = (por_archivo[ids[1]]["propuesta"] or {}).get("departamento", {}).get("id")
    otro = next(x["id"] for x in deps if x["id"] != sugerido)
    p1 = nuria("POST", f"/archivos/{ids[1]}/departamento-propuesto/confirmar", {"departamento_id": otro})
    assert p1["estado"] == "corregido" and p1["departamento_final"]["id"] == otro

    # Envío y candado
    dests = [x["id"] for x in nuria("GET", "/destinatarios")[:2]]
    env = nuria("POST", "/envios", {"lote_id": lote["id"], "archivos_ids": ids[:2], "destinatarios_ids": dests})
    d = nuria.carrega()
    for e in d["envios"]:
        _campos("/envios[]", e)
        for x in e["destinatarios"]:
            _campos("/envios[].destinatarios[]", x)
    bloqueo = carles("PUT", f"/lotes/{lote['id']}/archivos/{ids[0]}/decision",
                     {"decision": "retornado", "comentario": "Massa tard"}, ok=False)
    # Con todo decidido y enviado el lote se cierra; aun así, el candado es DECISION_BLOQUEADA (ver R6)
    assert bloqueo.status_code == 409 and bloqueo.json()["codigo"] == "DECISION_BLOQUEADA", bloqueo.text
    deshacer = nuria("POST", f"/archivos/{ids[0]}/departamento-propuesto/deshacer", ok=False)
    assert deshacer.status_code == 409 and deshacer.json()["codigo"] == "PROPUESTA_YA_RESUELTA"

    estados = {a["id"]: a["estado"] for a in nuria("GET", "/archivos")}
    informe = nuria("GET", f"/informes/{inf['id']}")
    comprobar("r4_recorrido", {
        "propuestas": [{"estado": p["estado"], "confianza_baja": p["confianza_baja"],
                        "propuesta": p["propuesta"] and p["propuesta"]["departamento"]["nombre"],
                        "opciones": [f"{o['departamento']['nombre']} {o['puntuacion']}" for o in p["opciones"]]}
                       for p in props],
        "departamento_final": [p0["departamento_final"]["nombre"], p1["departamento_final"]["nombre"]],
        "lote": {k: viejo.get(k) for k in ("codigo", "estado", "mensaje")},
        "lote_nuevo": {k: nuevo.get(k) for k in ("codigo", "estado", "mensaje")},
        "envio": {"codigo": env["codigo"], "archivos": [a["nombre_archivo"] for a in env["archivos"]],
                  "destinatarios": [x["destinatario"]["nombre"] for x in env["destinatarios"]]},
        "estado_archivos": [estados[i] for i in ids],
        "estado_informe": informe["estado"],
        "cambiar_decision_tras_enviar": {"http": bloqueo.status_code, **{k: bloqueo.json().get(k) for k in ("codigo", "detalle")}},
        "lote_final": [{"archivo": it["archivo"]["nombre_archivo"], "decision": it["decision"],
                        "comentario": it["comentario"], "enviado": it["enviado"]}
                       for it in nuria("GET", f"/lotes/{lote['id']}")["items"]],
        "mensajes_a_nuria": [m[0] for m in sql("""select m.asunto from cat.mensaje m join cat.mensaje_receptor r on r.mensaje_id = m.id
                                                   where r.usuario_id = %s order by m.id""", (USUARIOS["nvalls"],))],
    })
