"""Lo que se exporta se puede volver a leer para vectorizar, en los tres formatos."""

from datetime import date

import pytest

from fdd_datos import extraer
from fdd_datos.exportar import exportar
from fdd_datos.informes import calcular


@pytest.mark.parametrize("formato", ["pdf", "xlsx", "docx"])
def test_ida_y_vuelta(conn, tmp_path, formato):
    t = calcular(conn, "SUBM", date(2025, 7, 1), date(2025, 7, 1), agrupacion="comarca")
    frags = extraer.extraer(exportar(t, tmp_path / f"x.{formato}", formato))
    assert frags
    assert all(texto.startswith(t.titulo) for _, texto in frags)
    todo = " ".join(texto for _, texto in frags)
    assert "Tarragonès" in todo and t.filas[-1][1] in todo     # una comarca y el total
    assert not any(texto.startswith(f"{t.titulo} · {t.titulo}") for _, texto in frags)


def test_limite_de_fragmentos(conn, tmp_path):
    t = calcular(conn, "SUBM", date(2025, 7, 1), date(2025, 7, 1), agrupacion="consorciado")
    frags = extraer.extraer(exportar(t, tmp_path / "x.xlsx", "xlsx"))
    assert len(frags) <= extraer.MAX_FRAGMENTOS


def test_formato_no_soportado(tmp_path):
    with pytest.raises(ValueError):
        extraer.extraer(tmp_path / "x.csv")
