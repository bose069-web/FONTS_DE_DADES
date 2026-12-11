"""F1 · Maqueta sola (file://): cada perfil recorre todas sus pantallas sin errores de JavaScript,
y la estructura de cada pantalla (títulos, columnas, botones, menú) no cambia sin querer."""
import pytest

from comun_front import CONTRASENYA_MAQUETA, LOGINS, MAQUETA, PANTALLAS, comprobar, entrar_maqueta


def test_acceso_incorrecto(pagina):
    pagina.goto(MAQUETA)
    pagina.wait_for_selector("#lg")
    assert pagina.locator("#le").is_hidden()
    pagina.fill("#lu", "nadie")
    pagina.fill("#lp", CONTRASENYA_MAQUETA)
    pagina.locator("#lg button[type=submit]").click()
    assert pagina.locator("#le").is_visible()
    assert pagina.locator(".app").count() == 0


def test_acceso_con_el_usuario_escrito(pagina):
    pagina.goto(MAQUETA)
    pagina.fill("#lu", "  NVALLS ")
    pagina.fill("#lp", CONTRASENYA_MAQUETA)
    pagina.locator("#lg button[type=submit]").click()
    pagina.wait_for_selector(".app .side nav")
    assert pagina.url.endswith("#inicio")
    assert ", Núria." in pagina.locator("#view").inner_text()


def test_acceso_con_el_correo(pagina):
    pagina.goto(MAQUETA)
    pagina.fill("#lu", "cmas@cat.example")
    pagina.fill("#lp", CONTRASENYA_MAQUETA)
    pagina.locator("#lg button[type=submit]").click()
    pagina.wait_for_selector(".app .side nav")
    assert ", Carles." in pagina.locator("#view").inner_text()


def test_correo_de_otro_dominio(pagina):
    pagina.goto(MAQUETA)
    pagina.fill("#lu", "cmas@gmail.com")
    pagina.fill("#lp", CONTRASENYA_MAQUETA)
    pagina.locator("#lg button[type=submit]").click()
    assert pagina.locator("#le").is_visible()
    assert pagina.locator(".app").count() == 0


def test_sin_contrasena(pagina):
    pagina.goto(MAQUETA)
    pagina.fill("#lu", "nvalls")
    pagina.locator("#lg button[type=submit]").click()
    assert pagina.locator("#le").is_visible()
    assert "contrasenya" in pagina.locator("#le").inner_text().lower()
    assert pagina.locator(".app").count() == 0


def test_sin_accesos_de_ejemplo(pagina):
    pagina.goto(MAQUETA)
    pagina.wait_for_selector("#lg")
    assert pagina.locator("[data-as], .demo-acc").count() == 0


@pytest.mark.parametrize("login", sorted(LOGINS))
def test_todas_las_pantallas(pagina, login):
    entrar_maqueta(pagina, login)
    estructura = {}
    for h in PANTALLAS[login]:
        pagina.ir(h)
        assert pagina.locator("#view").inner_text().strip(), f"{login} {h}: la pantalla sale vacía"
        estructura[h] = pagina.estructura()
    comprobar(f"f1_maqueta_{login}", estructura)


def test_castellano(nueva_pagina):
    p = nueva_pagina(idioma="es")
    entrar_maqueta(p, "nvalls")
    for h in PANTALLAS["nvalls"]:
        p.ir(h)
    p.ir("#inicio")
    comprobar("f1_maqueta_nvalls_es", p.estructura())
    p.sin_errores()


def test_cambiar_de_idioma_sin_salir(pagina):
    entrar_maqueta(pagina, "cmas")
    ca = pagina.locator(".side nav").inner_text()
    pagina.locator("[data-lang=es]").first.click()
    pagina.wait_for_timeout(150)
    es = pagina.locator(".side nav").inner_text()
    assert ca != es and pagina.evaluate("document.documentElement.lang") == "es"
    pagina.locator("[data-lang=ca]").first.click()
    pagina.wait_for_timeout(150)
    assert pagina.locator(".side nav").inner_text() == ca


def test_salir(pagina):
    entrar_maqueta(pagina, "lsoler")
    pagina.locator("#logout").click()
    pagina.wait_for_selector("#lg")
    # Una ruta interna sin sesión vuelve al acceso
    pagina.evaluate("go('#lotes')")
    pagina.wait_for_selector("#lg")


def test_la_sesion_y_la_pantalla_se_guardan_al_recargar(pagina):
    """Se sirve la maqueta desde un origen http falso (con config.js sin API) porque el localStorage de
    file:// en Chromium headless a veces se pierde al recargar, y eso no pasa en un navegador normal."""
    from comun_front import FRONT

    def servir(route):
        nombre = route.request.url.split("maqueta.test/")[1].split("#")[0] or "index.html"
        if nombre == "config.js":
            return route.fulfill(body='window.FDD_CONFIG = {API_URL: ""}; window.FDD_API = "";',
                                 content_type="application/javascript")
        f = FRONT / nombre
        if not f.is_file():
            return route.fulfill(status=404)
        tipo = "text/html" if nombre.endswith(".html") else "application/javascript"
        route.fulfill(body=f.read_bytes(), content_type=tipo + "; charset=utf-8")

    pagina.route("http://maqueta.test/**", servir)
    pagina.goto("http://maqueta.test/index.html")
    pagina.fill("#lu", "nvalls")
    pagina.fill("#lp", CONTRASENYA_MAQUETA)
    pagina.locator("#lg button[type=submit]").click()
    pagina.wait_for_selector(".app .side nav")
    pagina.ir("#archivos")
    pagina.reload()
    pagina.wait_for_function("() => !!document.querySelector('.app .side nav')")
    assert pagina.url.endswith("#archivos") and pagina.locator("#lg").count() == 0
    assert "Connectat a l'API" not in pagina.locator(".side").inner_text()
