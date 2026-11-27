"""Reglas de negocio que garantiza la base de datos."""

import psycopg
import pytest
from psycopg import errors

from conftest import CARLES, LAIA, NURIA


def falla(conn, sql, args=(), error=errors.CheckViolation, mensaje=None):
    with pytest.raises(error) as e, conn.transaction():
        conn.execute(sql, args)
    if mensaje:
        assert mensaje in str(e.value)


def un_archivo(conn) -> int:
    return conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]


def lote(conn, redactor=NURIA, revisor=CARLES, codigo="L-TEST") -> int:
    return conn.execute("INSERT INTO lote_revision (codigo, redactor_id, revisor_id) VALUES (%s, %s, %s) "
                        "RETURNING id", (codigo, redactor, revisor)).fetchone()[0]


def test_tablas(conn):
    n = conn.execute("SELECT count(*) FROM information_schema.tables "
                     "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'").fetchone()[0]
    assert n == 33


def test_nadie_revisa_su_propio_lote(conn):
    falla(conn, "INSERT INTO lote_revision (codigo, redactor_id, revisor_id) VALUES ('L', %s, %s)",
          (CARLES, CARLES))


def test_el_revisor_necesita_rol_de_revisor(conn):
    falla(conn, "INSERT INTO lote_revision (codigo, redactor_id, revisor_id) VALUES ('L', %s, %s)",
          (CARLES, NURIA), mensaje="no tiene rol de revisor")


def test_retornar_exige_comentario(conn):
    lid, aid = lote(conn), un_archivo(conn)
    conn.execute("INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)", (lid, aid))
    falla(conn, "UPDATE incluye SET decision = 'retornado', comentario = '  ', decidido_por = %s, "
                "decidido_en = now() WHERE lote_id = %s", (CARLES, lid))


def test_solo_decide_el_revisor(conn):
    lid, aid = lote(conn), un_archivo(conn)
    conn.execute("INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)", (lid, aid))
    falla(conn, "UPDATE incluye SET decision = 'aprobado', decidido_por = %s, decidido_en = now() "
                "WHERE lote_id = %s", (LAIA, lid), mensaje="solo el revisor")


def test_un_archivo_no_esta_en_dos_lotes(conn):
    aid = un_archivo(conn)
    conn.execute("INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)", (lote(conn), aid))
    falla(conn, "INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)",
          (lote(conn, codigo="L-2"), aid), errors.UniqueViolation)


def test_solo_se_envia_lo_aprobado_y_luego_no_cambia(conn):
    lid, aid = lote(conn), un_archivo(conn)
    dest = conn.execute("SELECT min(id) FROM destinatario").fetchone()[0]
    conn.execute("INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)", (lid, aid))
    eid = conn.execute("INSERT INTO envio (lote_id, destinatario_id) VALUES (%s, %s) RETURNING id",
                       (lid, dest)).fetchone()[0]
    falla(conn, "INSERT INTO envio_archivo (envio_id, archivo_id, lote_id) VALUES (%s, %s, %s)",
          (eid, aid, lid), mensaje="solo se pueden enviar archivos aprobados")
    conn.execute("UPDATE incluye SET decision = 'aprobado', decidido_por = %s, decidido_en = now() "
                 "WHERE lote_id = %s", (CARLES, lid))
    conn.execute("INSERT INTO envio_archivo (envio_id, archivo_id, lote_id) VALUES (%s, %s, %s)",
                 (eid, aid, lid))
    falla(conn, "UPDATE incluye SET decision = 'retornado', comentario = 'tard' WHERE lote_id = %s",
          (lid,), mensaje="ya se ha enviado")
    falla(conn, "DELETE FROM destinatario WHERE id = %s", (dest,), errors.ForeignKeyViolation)


def test_un_solo_cambio_pendiente_por_informe(conn):
    inf, ver = conn.execute("SELECT informe_id, id FROM version_informe LIMIT 1").fetchone()
    sql = ("INSERT INTO cambio (informe_id, version_origen_id, usuario_id, peticion, tipo) "
           "VALUES (%s, %s, %s, 'només Tarragonès', 'filtro')")
    conn.execute(sql, (inf, ver, NURIA))
    falla(conn, sql, (inf, ver, NURIA), errors.UniqueViolation)


def test_cambio_confirmado_lleva_version_del_mismo_informe(conn):
    (i1, v1), (i2, v2) = conn.execute("SELECT informe_id, id FROM version_informe LIMIT 2").fetchall()
    falla(conn, "INSERT INTO cambio (informe_id, version_origen_id, version_resultado_id, usuario_id, "
                "peticion, tipo, estado) VALUES (%s, %s, %s, %s, 'x', 'texto', 'confirmado')",
          (i1, v1, v2, NURIA), errors.ForeignKeyViolation)
    falla(conn, "INSERT INTO cambio (informe_id, version_origen_id, usuario_id, peticion, tipo, estado) "
                "VALUES (%s, %s, %s, 'x', 'texto', 'confirmado')", (i1, v1, NURIA))


def test_cumple_lo_calcula_la_base(conn):
    fila = conn.execute("""SELECT count(*) FILTER (WHERE a.cumple <> (a.valor <= coalesce(p.limite_legal, 'infinity')
                                                       AND a.valor >= coalesce(p.limite_min, '-infinity')))
                           FROM analitica a JOIN parametro_calidad p ON p.id = a.parametro_id""").fetchone()
    assert fila[0] == 0


def test_importe_es_m3_por_tarifa(conn):
    assert conn.execute("SELECT count(*) FROM facturacion "
                        "WHERE importe_eur <> round(m3_facturados * tarifa_eur_m3, 2)").fetchone()[0] == 0


def test_decision_sin_fecha_no_vale(conn):
    lid, aid = lote(conn), un_archivo(conn)
    conn.execute("INSERT INTO incluye (lote_id, archivo_id) VALUES (%s, %s)", (lid, aid))
    falla(conn, "UPDATE incluye SET decision = 'aprobado', decidido_por = %s WHERE lote_id = %s",
          (CARLES, lid))
