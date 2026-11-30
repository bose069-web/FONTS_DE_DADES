"""B6 · Validación de entrada y errores en catalán para la UI."""
from pathlib import Path

import yaml

from app.errores import CATALOGO


def test_el_catalogo_coincide_con_el_contrato():
    contrato = yaml.safe_load((Path(__file__).resolve().parent.parent / "openapi.yaml").read_text(encoding="utf-8"))
    codigos = set(contrato["components"]["schemas"]["Error"]["properties"]["codigo"]["enum"])
    assert codigos == set(CATALOGO)
    for codigo, (status, ca, es) in CATALOGO.items():
        assert ca and es and ca != es and 400 <= status < 600, codigo


def test_sin_token_o_token_falso(api):
    from fastapi.testclient import TestClient
    from app.main import app

    c = TestClient(app)
    r = c.get("/v1/yo")
    assert r.status_code == 401 and r.json() == {"codigo": "NO_AUTENTICADO", "missatge": "Cal iniciar sessió.", "mensaje": "Hay que iniciar sesión."}
    assert c.get("/v1/yo", headers={"Authorization": "Bearer xxx.yyy.zzz"}).status_code == 401


def test_validacion_por_campo_en_catalan(api):
    r = api.como("nvalls").post("/informes", {"plantilla_id": "abc", "parametros": {"periodo_inicio": "ahir"}})
    assert r.status_code == 422
    j = r.json()
    assert j["codigo"] == "VALIDACION" and j["missatge"] == "Revisa les dades del formulari."
    assert j["campos"]["plantilla_id"] == "Ha de ser un número enter."
    assert j["campos"]["parametros.periodo_inicio"] == "Ha de ser una data (AAAA-MM-DD)."
    assert j["campos"]["parametros.periodo_fin"] == "És obligatori."


def test_periodo_al_reves(api):
    from conftest import sub
    r = api.como("nvalls").post("/informes", {"plantilla_id": sub(), "parametros": {"periodo_inicio": "2026-10-01", "periodo_fin": "2026-09-01"}})
    assert r.json()["campos"] == {"periodo_fin": "Ha de ser posterior a l'inici."}


def test_usuario_sin_roles(api, sql):
    sql("insert into auth.users (id, email) values ('44444444-4444-4444-8444-444444444444', 'nou@cat.example')")
    import conftest
    conftest.USUARIOS["nou"] = "44444444-4444-4444-8444-444444444444"
    r = api.como("nou").get("/yo")
    assert r.status_code == 200 and r.json()["roles"] == []
    r = api.como("nou").post("/lotes", {"archivos_ids": [1], "revisor_id": conftest.USUARIOS["cmas"]})
    assert r.status_code == 403 and r.json()["codigo"] == "SIN_ROLES"
    assert api.como("lsoler").patch("/usuarios/44444444-4444-4444-8444-444444444444", {"roles": []}).json()["codigo"] == "SIN_ROLES"
    r = api.como("lsoler").patch("/usuarios/44444444-4444-4444-8444-444444444444", {"roles": ["redactor"], "departamento_id": 1})
    assert r.json()["roles"] == ["redactor"]


def test_usuario_desactivado_no_entra(api, sql):
    sql("update cat.usuario set activo = false where email = 'aroig@cat.example'")
    assert api.como("aroig").get("/yo").json()["codigo"] == "SIN_PERMISO"


def test_lista_de_revisores_para_la_redactora(api):
    r = api.como("nvalls").get("/usuarios", params={"rol": "revisor"}).json()
    assert {u["nombre"] for u in r} == {"Carles Mas", "Jordi Puig"} and "email" not in r[0]
    assert "email" in api.como("lsoler").get("/usuarios").json()[0]


def test_preferencias_propias(api):
    r = api.como("cmas").patch("/yo", {"idioma": "es", "tema": "oscuro", "preferencias": {"densidad": "compacta"}})
    assert r.status_code == 200 and r.json()["idioma"] == "es" and r.json()["preferencias"] == {"densidad": "compacta"}
    assert api.como("cmas").patch("/yo", {"tema": "rosa"}).json()["campos"] == {"tema": "Valor no permès."}


def test_catalogos_y_actividad(api, informe):
    nv = api.como("nvalls")
    assert len(nv.get("/comarcas").json()) == 7 and len(nv.get("/departamentos").json()) == 7
    assert len(nv.get("/consorciados", params={"tipo": "industria"}).json()) == 3
    pl = nv.get("/plantillas").json()
    assert next(p for p in pl if p["codigo"] == "subministrament")["tipo"] == "dades"
    assert nv.get("/actividad").json()[0]["accion"] == "informe_creado"
    f = nv.post("/filtros", {"nombre": "Només Tarragonès", "criterios": {"comarcas_ids": [1]}})
    assert f.status_code == 201 and nv.post("/filtros", {"nombre": "Només Tarragonès"}).status_code == 409
    assert nv.delete(f"/filtros/{f.json()['id']}").status_code == 204
