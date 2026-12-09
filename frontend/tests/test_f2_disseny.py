"""F2 · Diseño: lo que se arregló en la maqueta no tiene que volver a romperse.

- Ninguna pantalla se sale por la derecha (escritorio y móvil).
- Acceso y Missatgeria caben sin scroll en 1440×900 («Accés i Missatgeria sense scroll», 30/11).
- La barra lateral ocupa toda la altura («Barra lateral que ocupa tota l'alçada», 30/11).
- Nou informe, diseño A (04/12): selectores de ancho igual, campos de 40 px, pasos en dos columnas;
  en móvil una columna, selectores en 2 columnas y botones de 44 px.
"""
import pytest

from comun_front import LOGINS, MAQUETA, PANTALLAS, entrar_maqueta

TAMANOS = {"escritorio": (1440, 900), "portatil": (1280, 720), "movil": (390, 844)}


def _desborde(p) -> list[str]:
    """Elementos visibles que salen por la derecha de la ventana."""
    return p.evaluate("""() => {
        const w = document.documentElement.clientWidth, out = [];
        if (document.documentElement.scrollWidth > w + 1) out.push('documento: ' + document.documentElement.scrollWidth + ' > ' + w);
        return out;
    }""")


@pytest.mark.parametrize("tamano", sorted(TAMANOS))
@pytest.mark.parametrize("login", sorted(LOGINS))
def test_nada_se_sale_por_la_derecha(nueva_pagina, login, tamano):
    ancho, alto = TAMANOS[tamano]
    p = nueva_pagina(ancho=ancho, alto=alto)
    entrar_maqueta(p, login)
    malas = {}
    for h in PANTALLAS[login]:
        p.ir(h)
        d = _desborde(p)
        if d:
            malas[h] = d
    assert not malas, f"Pantallas con scroll horizontal ({tamano}): {malas}"
    p.sin_errores()


def _scroll_vertical(p) -> int:
    return p.evaluate("document.documentElement.scrollHeight - innerHeight")


def test_acceso_sin_scroll(nueva_pagina):
    p = nueva_pagina(ancho=1440, alto=900)
    p.goto(MAQUETA)
    p.wait_for_selector("#lg")
    assert _scroll_vertical(p) <= 1
    p.sin_errores()


@pytest.mark.parametrize("login", sorted(LOGINS))
def test_missatgeria_sin_scroll(nueva_pagina, login):
    p = nueva_pagina(ancho=1440, alto=900)
    entrar_maqueta(p, login)
    p.ir("#missatges")
    assert _scroll_vertical(p) <= 1
    p.sin_errores()


@pytest.mark.parametrize("login", sorted(LOGINS))
def test_barra_lateral_de_arriba_abajo(nueva_pagina, login):
    p = nueva_pagina(ancho=1440, alto=900)
    entrar_maqueta(p, login)
    for h in PANTALLAS[login]:
        p.ir(h)
        p.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        p.wait_for_timeout(50)
        r = p.evaluate("""() => { const b = document.querySelector('.side').getBoundingClientRect();
                                  return { top: b.top, bottom: b.bottom, alto: innerHeight }; }""")
        assert r["top"] <= 0.5 and r["bottom"] >= r["alto"] - 1, f"{h}: la barra lateral no llega de arriba abajo {r}"
    p.sin_errores()


def _form_nou(p) -> dict:
    return p.evaluate("""() => {
        const f = document.querySelector('#nform');
        if (!f) return null;
        const R = el => el.getBoundingClientRect();
        const grupos = [...f.querySelectorAll('.seg.eq')].map(g => {
            const bs = [...g.querySelectorAll('button')];
            return { etiqueta: g.getAttribute('aria-label'), anchos: bs.map(b => Math.round(R(b).width)),
                     altos: bs.map(b => Math.round(R(b).height)), columnas: new Set(bs.map(b => Math.round(R(b).left))).size };
        });
        const campos = [...f.querySelectorAll('.ffld input:not([type=checkbox]):not([type=radio]), .ffld select, .msel-b')]
            .filter(e => e.offsetParent).map(e => ({ id: e.id || e.className, alto: Math.round(R(e).height) }));
        const pasos = [...f.querySelectorAll('.fstep')].map(s => getComputedStyle(s).gridTemplateColumns);
        const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
        return { grupos, campos, pasos, zoom };
    }""")


def test_nou_informe_escritorio(nueva_pagina):
    p = nueva_pagina(ancho=1440, alto=900)
    entrar_maqueta(p, "nvalls")
    p.ir("#nou")
    f = _form_nou(p)
    assert f, "No se encuentra el formulario #nform"
    z = f["zoom"]
    assert len(f["grupos"]) >= 3, "Faltan selectores (Període, Tipus de consorciat, Agrupa per)"
    for g in f["grupos"]:
        assert max(g["anchos"]) - min(g["anchos"]) <= 1, f"{g['etiqueta']}: botones de ancho distinto {g['anchos']}"
        assert g["columnas"] == len(g["anchos"]), f"{g['etiqueta']}: en escritorio va en una sola fila"
        assert min(g["altos"]) >= round(40 * z) - 1
    for c in f["campos"]:
        assert abs(c["alto"] - 40 * z) <= 1.5, f"Campo {c['id']}: {c['alto']} px (tiene que ser 40)"
    for cols in f["pasos"]:
        assert cols.split()[0] == "210px", f"Paso con columnas {cols}: el título va en una columna de 210 px"
    p.sin_errores()


def test_nou_informe_movil(nueva_pagina):
    p = nueva_pagina(ancho=390, alto=844)
    entrar_maqueta(p, "nvalls")
    p.ir("#nou")
    f = _form_nou(p)
    assert f
    z = f["zoom"]
    for cols in f["pasos"]:
        assert len(cols.split()) == 1, f"En móvil cada paso va en una columna ({cols})"
    for g in f["grupos"]:
        assert g["columnas"] <= 2, f"{g['etiqueta']}: en móvil, como mucho 2 columnas"
        assert min(g["altos"]) >= round(44 * z) - 1, f"{g['etiqueta']}: botones de menos de 44 px en móvil"
    assert not _desborde(p)
    p.sin_errores()
