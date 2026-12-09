"""R1 · Contrato: backend ↔ openapi.yaml ↔ frontend (api.js).

Falla si alguien borra o renombra una ruta que el frontend usa, si se añade una ruta sin
documentarla en openapi.yaml o si cambia un código de error (el frontend decide con el código).
"""
import re
from pathlib import Path

import yaml

from snapshots import comprobar

RAIZ = Path(__file__).resolve().parents[3]
API_JS = RAIZ / "frontend" / "api.js"
OPENAPI = RAIZ / "backend" / "openapi.yaml"
METODOS = {"get", "post", "put", "patch", "delete"}


def _rutas_app() -> set[tuple[str, str]]:
    """Rutas que publica hoy la app (sale del esquema OpenAPI que genera FastAPI)."""
    from app.main import app

    app.openapi_schema = None
    paths = app.openapi()["paths"]
    return {(m.upper(), p) for p, ops in paths.items() if p.startswith("/v1/") for m in ops if m in METODOS}


def _plano(ruta: str) -> str:
    """/lotes/{lote_id}/archivos/{archivo_id} → /lotes/{}/archivos/{}"""
    return re.sub(r"\{[^}]*\}", "{}", ruta)


def _rutas_openapi() -> set[tuple[str, str]]:
    doc = yaml.safe_load(OPENAPI.read_text(encoding="utf-8"))
    return {(m.upper(), "/v1" + _plano(p)) for p, ops in doc["paths"].items() for m in ops if m in METODOS}


def _llamadas_frontend() -> set[tuple[str, str]]:
    """Todas las llamadas call("MÉTODO", "/ruta") o call("MÉTODO", `/ruta/${x}`) de api.js."""
    js = API_JS.read_text(encoding="utf-8")
    out = set()
    for m, ruta in re.findall(r"""call\(\s*"([A-Z]+)"\s*,\s*[`"]([^`"]+)[`"](?!\s*\+)""", js):
        ruta = re.sub(r"\$\{[^}]*\}", "{}", ruta)
        ruta = ruta.split("?")[0]
        out.add((m, "/v1" + ruta))
    # "/lotes/" + l.id → /lotes/{}
    for m, ruta in re.findall(r"""call\(\s*"([A-Z]+)"\s*,\s*"([^"]+/)"\s*\+""", js):
        out.add((m, "/v1" + ruta + "{}"))
    return out


def test_todas_las_rutas_del_backend_estan_en_openapi():
    sin_documentar = {(m, p) for m, p in _rutas_app() if (m, _plano(p)) not in _rutas_openapi()}
    assert not sin_documentar, f"Rutas del backend que no están en openapi.yaml: {sorted(sin_documentar)}"


def test_todo_lo_que_llama_el_frontend_existe_en_el_backend():
    app = {(m, _plano(p)) for m, p in _rutas_app()} | {("POST", "/v1/dev/token")}  # /dev/token: servidor_dev.py
    llamadas = _llamadas_frontend()
    assert len(llamadas) >= 15, "El extractor de llamadas de api.js ya no encuentra las llamadas: revísalo"
    faltan = sorted(llamadas - app)
    assert not faltan, f"api.js llama a rutas que el backend no tiene: {faltan}"


def test_rutas_del_backend_no_cambian():
    comprobar("r1_rutas_backend", sorted(f"{m} {p}" for m, p in _rutas_app()))


def test_llamadas_del_frontend_no_cambian():
    comprobar("r1_llamadas_frontend", sorted(f"{m} {p}" for m, p in _llamadas_frontend()))


def test_catalogo_de_errores_estable():
    """Códigos, estados HTTP y textos: el frontend los enseña tal cual o decide con el código."""
    from app.errores import CAMPOS_CA, CATALOGO

    comprobar("r1_errores", {c: {"http": s, "ca": ca, "es": es} for c, (s, ca, es) in CATALOGO.items()})
    comprobar("r1_errores_campos", CAMPOS_CA)


def test_codigos_que_usa_el_frontend_existen():
    from app.errores import CATALOGO

    js = API_JS.read_text(encoding="utf-8")
    usados = set(re.findall(r"""codigo\s*===?\s*"([A-Z_]+)\"""", js))
    assert usados, "api.js ya no compara ningún código de error: revisa este test"
    assert usados <= set(CATALOGO), f"api.js usa códigos que el backend no tiene: {sorted(usados - set(CATALOGO))}"
