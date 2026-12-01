"""Las cifras del informe salen de la base y cuadran entre agrupaciones."""

from datetime import date

import pytest

from fdd_datos.informes import calcular, fmt, nombre_periodo

INI, FIN = date(2025, 1, 1), date(2025, 12, 1)


def total(tabla) -> str:
    return next(f for f in tabla.filas if f[0] == "Total")[1]


@pytest.mark.parametrize("plantilla", ["SUBM", "FACT"])
def test_agrupar_no_cambia_el_total(conn, plantilla):
    totales = {total(calcular(conn, plantilla, INI, FIN, agrupacion=a))
               for a in ("comarca", "tipo", "mes", "consorciado")}
    assert len(totales) == 1


def test_filtrar_suma_las_partes(conn):
    def m3(filtros):
        return float(total(calcular(conn, "SUBM", INI, FIN, filtros)).replace(".", ""))
    assert m3({"tipo": "municipio"}) + m3({"tipo": "industria"}) == pytest.approx(m3({}), abs=2)


def test_las_cifras_del_resumen_estan_en_la_tabla(conn):
    t = calcular(conn, "FACT", INI, FIN)
    assert total(t)  # m³ de la fila Total
    assert next(f for f in t.filas if f[0] == "Total")[2] in t.resumen[0]


@pytest.mark.parametrize("plantilla", ["SUBM", "SEQ", "QUAL", "FACT", "ENER", "INV", "MEM"])
def test_todas_las_plantillas(conn, plantilla):
    t = calcular(conn, plantilla, date(2026, 1, 1), date(2026, 3, 1))
    assert t.filas and t.resumen and all(len(f) == len(t.columnas) for f in t.filas)


def test_formato_catalan():
    assert fmt(1234567.891, 2) == "1.234.567,89"
    assert nombre_periodo(date(2026, 4, 1), date(2026, 6, 1)) == "el 2n trimestre de 2026"
    assert nombre_periodo(INI, FIN) == "l'any 2025"
    assert nombre_periodo(date(2026, 7, 1), date(2026, 7, 1)) == "juliol de 2026"
