"""Constantes y ayudas comunes de los tests del frontend (Playwright y Selenium).

Están aquí y no en conftest.py para poder importarlas desde las dos carpetas sin choque de nombres.
"""
import os
import sys
from pathlib import Path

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

# La maqueta pide contraseña pero no la comprueba (no tiene ninguna guardada)
CONTRASENYA_MAQUETA = "maqueta"

# Pantallas de la barra lateral de cada perfil (y otras a las que se llega con enlaces)
PANTALLAS = {
    "nvalls": ["#inicio", "#nou", "#tauler", "#archivos", "#envios", "#lotes", "#missatges", "#ajustos", "#informe/1", "#lote/1"],
    "cmas": ["#inicio", "#tauler", "#lotes", "#envios", "#missatges", "#ajustos", "#lote/1", "#revisio"],
    "lsoler": ["#inicio", "#admin", "#usuarios", "#destinatarios", "#archivos", "#envios", "#lotes", "#missatges", "#ajustos"],
}


def comprobar(nombre, valor):
    _comprobar(nombre, valor, SNAPSHOTS)


def entrar_maqueta(p, login: str):
    p.goto(MAQUETA)
    p.wait_for_selector("#lg")
    p.fill("#lu", login)
    p.fill("#lp", CONTRASENYA_MAQUETA)
    p.locator("#lg button[type=submit]").click()
    p.wait_for_selector(".app .side nav")


CONFIG_DEV = """window.FDD_CONFIG = { API_URL: "auto", AUTH: "dev", SUPABASE_URL: "", SUPABASE_ANON_KEY: "", EMAIL_DOMAIN: "cat.example" };
(function (c) { var u = c.API_URL; if (u === "auto") u = /^https?:$/.test(location.protocol) ? location.origin + "/v1" : "";
  window.FDD_API = u ? String(u).replace(/\\/+$/, "") : ""; })(window.FDD_CONFIG);"""


def entrar_api(p, login: str):
    p.goto(p.servidor.base + "/")
    p.wait_for_selector("#lg")
    p.fill("#lu", login)
    p.locator("#lg button[type=submit]").click()
    p.wait_for_selector(".app .side nav")
    p.wait_for_function("() => document.body.style.cursor === ''")
