"""Selenium (WebDriver) para los tests de la maqueta conectada a la API (los mismos casos que test_f3_api.py).

El servidor (servidor_dev.py con una base limpia) es el mismo fixture `servidor` de ../conftest.py.
Driver: Selenium Manager baja el chromedriver que toca para el Chrome o el Edge instalado.
Navegador: FDD_NAVEGADOR=chrome (por defecto) o edge. FDD_VER=1 para verlo en pantalla.
"""
import os

import pytest
from selenium import webdriver
from selenium.common.exceptions import (ElementClickInterceptedException, StaleElementReferenceException,
                                        WebDriverException)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# config.js del repositorio lleva AUTH "supabase": en los tests se fuerza el modo «dev» antes de que cargue
# (config.js no puede sobrescribir FDD_CONFIG porque el setter no hace nada).
CONFIG_DEV = """
Object.defineProperty(window, 'FDD_CONFIG', {
  configurable: false,
  get() { return { API_URL: 'auto', AUTH: 'dev', SUPABASE_URL: '', SUPABASE_ANON_KEY: '', EMAIL_DOMAIN: 'cat.example' }; },
  set(_) {}
});
"""


def _driver():
    nav = os.environ.get("FDD_NAVEGADOR", "chrome").lower()
    opts = webdriver.EdgeOptions() if nav in ("edge", "msedge") else webdriver.ChromeOptions()
    if os.environ.get("FDD_VER") != "1":
        opts.add_argument("--headless=new")
    for a in ("--no-sandbox", "--window-size=1440,900", "--lang=ca-ES"):
        opts.add_argument(a)
    opts.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    try:
        d = webdriver.Edge(options=opts) if nav in ("edge", "msedge") else webdriver.Chrome(options=opts)
    except WebDriverException as e:
        pytest.exit(f"Selenium no puede abrir {nav}: {e.msg}", 2)
    d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": CONFIG_DEV})
    return d


class Web:
    """El navegador con lo que hacen los tests: entrar, ir a una pantalla, esperar a la API, leer errores."""

    def __init__(self, driver, servidor):
        self.d, self.servidor, self.ignorar = driver, servidor, ["favicon.ico"]  # Chrome lo pide solo; la maqueta no tiene
        self.espera = WebDriverWait(driver, 15)

    # --- buscar y actuar
    def css(self, sel):
        return self.d.find_element(By.CSS_SELECTOR, sel)

    def todos(self, sel):
        return self.d.find_elements(By.CSS_SELECTOR, sel)

    def visible(self, sel):
        return self.espera.until(EC.visibility_of_element_located((By.CSS_SELECTOR, sel)))

    def clic(self, sel):
        """Clic como una persona: centra el elemento y, si algo lo tapa un momento (la animación del diálogo
        o un aviso), vuelve a probar hasta que se puede."""
        def intenta(d):
            el = d.find_element(By.CSS_SELECTOR, sel)
            if not (el.is_displayed() and el.is_enabled()):
                return False
            d.execute_script("arguments[0].scrollIntoView({block: 'center'})", el)
            try:
                el.click()
                return True
            except (ElementClickInterceptedException, StaleElementReferenceException):
                return False
        self.espera.until(intenta)

    def escribe(self, sel, texto):
        el = self.visible(sel)
        el.clear()
        el.send_keys(texto)

    def js(self, codigo, *args):
        return self.d.execute_script(codigo, *args)

    # --- la app
    def entrar(self, login):
        self.d.get(self.servidor.base + "/")
        self.visible("#lg")
        self.escribe("#lu", login)
        self.clic("#lg button[type=submit]")
        self.visible(".app .side nav")
        self.espera_api()

    def ir(self, hash_):
        self.js("go(arguments[0])", hash_)
        self.espera_api()

    def espera_api(self):
        """api.js pone el cursor en «progress» mientras llama a la API."""
        self.espera.until(lambda d: d.execute_script("return document.body.style.cursor === ''"))
        self.d.implicitly_wait(0)

    def toast(self):
        return self.visible("#toast.on").text

    def errores(self):
        """console.error y excepciones de JavaScript, sin los códigos HTTP que el test espera."""
        out = []
        for e in self.d.get_log("browser"):
            if e["level"] != "SEVERE":
                continue
            if any(x in e["message"] for x in self.ignorar):
                continue
            out.append(e["message"])
        return out


@pytest.fixture
def web(servidor):
    d = _driver()
    w = Web(d, servidor)
    try:
        yield w
        errs = w.errores()
        assert not errs, "Errores de JavaScript:\n" + "\n".join(errs)
    finally:
        d.quit()
