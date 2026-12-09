"""Vectorización y enrutado con embeddings de prueba (sin Ollama)."""

import psycopg
import pytest

from conftest import NURIA
from fdd_datos import muestras, vector

EMB = vector.Hashing()


@pytest.fixture
def con_perfiles(conn):
    vector.actualizar_perfiles(conn, EMB)
    return conn


def test_vectorizar_guarda_fragmentos(conn):
    aid = conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]
    n = vector.vectorizar(conn, aid, EMB)
    assert n == conn.execute("SELECT count(*) FROM fragmento WHERE archivo_id = %s", (aid,)).fetchone()[0]
    assert vector.vectorizar(conn, aid, EMB) == n             # repetir sustituye, no duplica
    assert conn.execute("SELECT count(*) FROM fragmento WHERE archivo_id = %s", (aid,)).fetchone()[0] == n


def test_proponer_sin_perfiles(conn):
    aid = conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]
    vector.vectorizar(conn, aid, EMB)
    with pytest.raises(LookupError):
        vector.proponer(conn, aid)


def test_flujo_completo(con_perfiles):
    conn = con_perfiles
    verdad = muestras.etiquetas(conn)
    props = {aid: vector.procesar_exportacion(conn, aid, EMB) for aid in verdad}
    assert len(props) == conn.execute("SELECT count(*) FROM propuesta_destino").fetchone()[0]

    for aid, p in props.items():
        estado = vector.decidir(conn, p.id, NURIA, verdad[aid])
        assert estado == ("confirmado" if p.departamento == verdad[aid] else "corregido")
    # el trigger clasifica el archivo con el departamento final
    assert conn.execute("""SELECT count(*) FROM archivo a JOIN propuesta_destino p ON p.archivo_id = a.id
                           WHERE a.departamento_id = p.departamento_final_id
                             AND a.estado_clasificacion = 'clasificado'""").fetchone()[0] == len(verdad)

    n = vector.actualizar_perfiles(conn, EMB)
    assert sum(n.values()) == len(verdad)
    r = vector.evaluar(conn, EMB)
    assert r["exportaciones"] == len(verdad) and r["acierto_global"] >= 0.9


def test_margen_pequeno_queda_para_revisar(con_perfiles):
    conn = con_perfiles
    aid = conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]
    vector.vectorizar(conn, aid, EMB)
    p = vector.proponer(conn, aid, margen_minimo=2.0)          # imposible de superar
    assert p.departamento is None
    fila = conn.execute("SELECT departamento_propuesto_id, detalle FROM propuesta_destino WHERE id = %s",
                        (p.id,)).fetchone()
    deps = {r[0] for r in conn.execute("SELECT codigo FROM departamento")}
    assert fila[0] is None and set(fila[1]["puntuaciones"]) == deps
    assert vector.decidir(conn, p.id, NURIA, "EXP") == "corregido"


def test_una_propuesta_decidida_no_se_reabre(con_perfiles):
    conn = con_perfiles
    aid = conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]
    p = vector.procesar_exportacion(conn, aid, EMB)
    vector.decidir(conn, p.id, NURIA, "EXP")
    with pytest.raises(psycopg.errors.CheckViolation, match="ya está decidida"), conn.transaction():
        vector.decidir(conn, p.id, NURIA, "QUA")


def test_buscar(con_perfiles):
    conn = con_perfiles
    for aid in muestras.etiquetas(conn):
        vector.vectorizar(conn, aid, EMB)
    res = vector.buscar(conn, "Qualitat de l'aigua analítiques clor", k=3, emb=EMB)
    assert len(res) == 3 and all(t.startswith("Qualitat") for _, t, _ in res)


def test_departamento_inexistente(con_perfiles):
    conn = con_perfiles
    aid = conn.execute("SELECT min(archivo_id) FROM exportacion").fetchone()[0]
    p = vector.procesar_exportacion(conn, aid, EMB)
    with pytest.raises(LookupError, match="departamento XXX"):
        vector.decidir(conn, p.id, NURIA, "XXX")
    # y la base tampoco deja decidir sin departamento final, aunque se salte decidir()
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE propuesta_destino SET estado = 'corregido', confirmado_por = %s, "
                     "confirmado_en = now() WHERE id = %s", (NURIA, p.id))
