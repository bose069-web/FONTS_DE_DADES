"""Los datos sintéticos respetan las proporciones del dossier."""

from datetime import date

import psycopg

from fdd_datos import sinteticos


def escalar(conn, sql, *args):
    return conn.execute(sql, args).fetchone()[0]


def test_consorciados(conn):
    assert escalar(conn, "SELECT count(*) FROM consorciado WHERE tipo = 'municipio'") == 70
    assert escalar(conn, "SELECT count(*) FROM consorciado WHERE tipo = 'industria'") == 27


def test_volumen_anual_y_reparto(conn):
    hm3 = escalar(conn, "SELECT sum(volumen_m3) / 1e6 FROM suministro "
                        "WHERE periodo BETWEEN '2025-01-01' AND '2025-12-01'")
    assert 75 <= hm3 <= 78
    mun = escalar(conn, """SELECT sum(s.volumen_m3) / sum(sum(s.volumen_m3)) OVER () FROM suministro s
                           JOIN punto_entrega pe ON pe.id = s.punto_id JOIN consorciado c ON c.id = pe.consorciado_id
                           WHERE s.periodo BETWEEN '2025-01-01' AND '2025-12-01'
                           GROUP BY c.tipo ORDER BY c.tipo = 'municipio' DESC LIMIT 1""")
    assert abs(float(mun) - 0.67) < 0.01


def test_pico_de_verano(conn):
    por_mes = dict(conn.execute("SELECT extract(month FROM periodo)::int, sum(volumen_m3)::float FROM suministro "
                                "WHERE periodo BETWEEN '2025-01-01' AND '2025-12-01' GROUP BY 1").fetchall())
    assert max(por_mes, key=por_mes.get) in (7, 8)
    assert por_mes[7] + por_mes[8] > 1.2 * (por_mes[1] + por_mes[2])


def test_se_factura_lo_suministrado(conn):
    dif = escalar(conn, """
        SELECT count(*) FROM (
          SELECT c.id, s.periodo, sum(s.volumen_m3) v FROM suministro s
          JOIN punto_entrega pe ON pe.id = s.punto_id JOIN consorciado c ON c.id = pe.consorciado_id
          GROUP BY 1, 2) s
        FULL JOIN facturacion f ON f.consorciado_id = s.id AND f.periodo = s.periodo
        WHERE f.m3_facturados IS DISTINCT FROM s.v""")
    assert dif == 0


def test_misma_semilla_mismos_datos(url):
    def huella():
        with psycopg.connect(url) as c:
            return c.execute("SELECT sum(volumen_m3), count(*) FROM suministro").fetchone()
    antes = huella()
    with psycopg.connect(url) as c:
        sinteticos.generar(c)
    assert huella() == antes


def test_meses():
    assert sinteticos.meses(date(2026, 2, 1), 3) == [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]
