"""Tests de regresión del frontend (maqueta v1.x + api.js) con Playwright.

- Maqueta sola: abre frontend/index.html con file://, como al hacer doble clic. No necesita nada más.
- Conectada: arranca backend/scripts/servidor_dev.py contra una base de tests limpia (Postgres + pgvector,
  el mismo de los tests del backend) y usa la maqueta conectada a la API, con el inicio de sesión de desarrollo.
  Si no hay Postgres, esos tests se saltan (y lo dicen).

Navegador: Chromium de Playwright si está instalado (`python -m playwright install chromium`);
si no, el Chrome o el Edge del sistema. Se puede forzar con FDD_NAVEGADOR=chrome|msedge|chromium.
"""
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
FRONT = RAIZ / "frontend"
BACK = RAIZ / "backend"
MAQUETA = (FRONT / "index.html").as_uri()
sys.path.insert(0, str(BACK / "tests" / "regresion"))
from snapshots import comprobar as _comprobar  # noqa: E402

SNAPSHOTS = Path(__file__).resolve().parent / "__snapshots__"
ADMIN_URL = os.environ.get("TEST_ADMIN_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
SECRETO = "secreto-de-tests-del-frontend-0123456789abcdef"

# Usuarios de demo de la maqueta y del seed del backend
LOGINS = {"nvalls": "Núria Valls", "cmas": "Carles Mas", "lsoler": "Laia Soler"}
UUID = {"nvalls": "00000000-0000-4000-8000-000000000001", "cmas": "00000000-0000-4000-8000-000000000002",
        "lsoler": "00000000-0000-4000-8000-000000000003"}

# Pantallas de la barra lateral de cada perfil (y otras a las que se llega con enlaces)
PANTALLAS = {
    "nvalls": ["#inicio", "#nou", "#tauler", "#archivos", "#envios", "#lotes", "#missatges", "#ajustos", "#informe/1", "#lote/1"],
    "cmas": ["#inicio", "#tauler", "#lotes", "#envios", "#missatges", "#ajustos", "#lote/1", "#revisio"],
    "lsoler": ["#inicio", "#admin", "#usuarios", "#destinatarios", "#archivos", "#envios", "#lotes", "#missatges", "#ajustos"],
}


def comprobar(nombre, valor):
    _comprobar(nombre, valor, SNAPSHOTS)


# ---- Navegador ----------------------------------------------------------------

@pytest.fixture(scope="session")
def navegador():
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as p:
        pedido = os.environ.get("FDD_NAVEGADOR")
        canales = [pedido] if pedido else [None, "chrome", "msedge"]
        ultimo = None
        for canal in canales:
            try:
                b = p.chromium.launch(headless=os.environ.get("FDD_VER") != "1",
                                      channel=None if canal in (None, "chromium") else canal)
                break
            except Error as e:
                ultimo = e
        else:
            pytest.exit(f"No hay navegador para Playwright: python -m playwright install chromium ({ultimo})", 2)
        yield b
        b.close()


class Pagina:
    """Página con los errores de JavaScript recogidos (pageerror y console.error)."""

    def __init__(self, page):
        self.page, self.errores = page, []
        page.on("pageerror", lambda e: self.errores.append(f"pageerror: {e}"))
        page.on("console", lambda m: m.type == "error" and self.errores.append(f"console.error: {m.text}"))

    def __getattr__(self, k):
        return getattr(self.page, k)

    def ir(self, hash_):
        """Navega como lo hace la app (go()) y espera a que se pinte."""
        self.page.evaluate("h => go(h)", hash_)
        self.page.wait_for_timeout(120)

    def estructura(self) -> dict:
        """Lo que se ve de la pantalla sin textos que cambian con la fecha: títulos, cabeceras de tabla y botones."""
        return self.page.evaluate("""() => {
            const salut = /^(Bon dia|Bona tarda|Bona nit|Buenos días|Buenas tardes|Buenas noches),/;
            const txt = sel => [...document.querySelectorAll(sel)]
                .map(x => x.textContent.replace(/\\s+/g, ' ').trim().replace(salut, '<salutació>,')).filter(Boolean);
            // Las tarjetas de relleno ([data-eq]) y el orden entre columnas dependen de la altura del texto,
            // que cambia con las fuentes de cada ordenador: no cuentan, y los títulos van ordenados.
            const fuera = el => el.closest('[data-eq]');
            const titulos = [...document.querySelectorAll('#view h1, #view h2, #view h3')].filter(x => !fuera(x))
                .map(x => x.textContent.replace(/\\s+/g, ' ').trim().replace(salut, '<salutació>,')).filter(Boolean).sort();
            return { titulos, columnas: txt('#view th'),
                     nav: txt('.side nav a'), botones: [...new Set(txt('#view button.btn'))].sort() };
        }""")

    def sin_errores(self):
        assert not self.errores, "Errores de JavaScript:\n" + "\n".join(self.errores)


def _nueva(navegador, request, ancho=1440, alto=900, idioma="ca"):
    ctx = navegador.new_context(viewport={"width": ancho, "height": alto}, locale="ca-ES")
    ctx.add_init_script(f"try {{ localStorage.setItem('cat-lang', '{idioma}') }} catch (e) {{}}")
    request.addfinalizer(ctx.close)
    return Pagina(ctx.new_page())


@pytest.fixture
def nueva_pagina(navegador, request):
    """nueva_pagina(ancho=…, alto=…, idioma=…) → Pagina en un contexto limpio (sin localStorage)."""
    return lambda **kw: _nueva(navegador, request, **kw)


@pytest.fixture
def pagina(nueva_pagina):
    p = nueva_pagina()
    yield p
    p.sin_errores()


def entrar_maqueta(p: Pagina, login: str):
    p.goto(MAQUETA)
    p.wait_for_selector("#lg")
    p.locator("[data-as]", has_text=login).click()
    p.wait_for_selector(".app .side nav")


# ---- Backend de tests (modo conectado) ---------------------------------------

def _hay_postgres() -> str | None:
    try:
        import psycopg

        with psycopg.connect(ADMIN_URL, connect_timeout=3):
            return None
    except Exception as e:  # noqa: BLE001
        return str(e).splitlines()[0]


def _psql(url, fichero):
    """Con psql si está; si no (Windows con Postgres en Docker), con psycopg."""
    if shutil.which("psql"):
        r = subprocess.run(["psql", url, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(fichero)], capture_output=True, text=True)
        assert r.returncode == 0, f"{fichero.name}: {r.stderr}"
        return
    import psycopg

    with psycopg.connect(url, autocommit=True) as c:
        c.execute(fichero.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def plantilla_bd():
    motivo = _hay_postgres()
    if motivo:
        pytest.skip(f"Sin Postgres en {ADMIN_URL} (docker compose up -d): {motivo}")
    import psycopg

    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute("drop database if exists fdd_front_tpl with (force)")
        c.execute("create database fdd_front_tpl")
    url = ADMIN_URL.rsplit("/", 1)[0] + "/fdd_front_tpl"
    for f in [BACK / "tests/sql/00_stub_supabase.sql", *sorted((BACK / "supabase/migrations").glob("*.sql")),
              BACK / "supabase/seed.sql"]:
        _psql(url, f)
    yield


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def servidor(plantilla_bd, tmp_path):
    """servidor_dev.py (API + frontend) en un puerto libre, con una base copiada de la plantilla."""
    import httpx
    import psycopg

    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute("drop database if exists fdd_front with (force)")
        c.execute("create database fdd_front template fdd_front_tpl")
    puerto = _puerto_libre()
    env = {**os.environ, "DATABASE_URL": ADMIN_URL.rsplit("/", 1)[0] + "/fdd_front", "SUPABASE_JWT_SECRET": SECRETO,
           "SUPABASE_URL": "", "OLLAMA_URL": "", "EMBEDDINGS": "hashing", "MARGEN_MINIMO": "0.02",
           "ENVIO_MODO": "simulado", "ALMACEN_DIR": str(tmp_path / "almacen"), "PYTHONUNBUFFERED": "1"}
    log = open(tmp_path / "servidor.log", "w")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "scripts.servidor_dev:app", "--port", str(puerto),
                             "--log-level", "warning"], cwd=BACK, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{puerto}"
    for _ in range(100):
        try:
            if httpx.get(base + "/salud", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if proc.poll() is not None:
            break
        time.sleep(0.15)
    else:
        proc.kill()
        pytest.fail("servidor_dev.py no arranca: " + (tmp_path / "servidor.log").read_text())
    if proc.poll() is not None:
        pytest.fail("servidor_dev.py se ha parado: " + (tmp_path / "servidor.log").read_text())
    yield Servidor(base)
    proc.terminate()
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


class Servidor:
    def __init__(self, base):
        self.base = base

    def api(self, login):
        """Cliente de la API como un usuario (para preparar datos y comprobar lo que ha hecho la pantalla)."""
        import httpx

        tk = httpx.post(self.base + "/v1/dev/token", json={"login": login}).json()["access_token"]
        return httpx.Client(base_url=self.base + "/v1", headers={"Authorization": f"Bearer {tk}"}, timeout=30)


CONFIG_DEV = """window.FDD_CONFIG = { API_URL: "auto", AUTH: "dev", SUPABASE_URL: "", SUPABASE_ANON_KEY: "", EMAIL_DOMAIN: "cat.example" };
(function (c) { var u = c.API_URL; if (u === "auto") u = /^https?:$/.test(location.protocol) ? location.origin + "/v1" : "";
  window.FDD_API = u ? String(u).replace(/\\/+$/, "") : ""; })(window.FDD_CONFIG);"""


@pytest.fixture
def conectada(servidor, nueva_pagina):
    """Página de la maqueta servida por servidor_dev.py con config.js en modo «dev» (sin Supabase)."""
    p = nueva_pagina()
    p.route("**/config.js", lambda r: r.fulfill(status=200, content_type="application/javascript", body=CONFIG_DEV))
    p.servidor = servidor
    yield p
    p.sin_errores()


def entrar_api(p: Pagina, login: str):
    p.goto(p.servidor.base + "/")
    p.wait_for_selector("#lg")
    p.fill("#lu", login)
    p.locator("#lg button[type=submit]").click()
    p.wait_for_selector(".app .side nav")
    p.wait_for_function("() => document.body.style.cursor === ''")
