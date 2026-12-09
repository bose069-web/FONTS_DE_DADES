"""Vectorización de exportaciones y enrutado al departamento (E-R v1.1).

Flujo al exportar un informe (lo llama el backend después de F8):

    procesar_exportacion(conn, archivo_id)
        1. extrae el texto del archivo exportado (PDF, Excel o Word) en fragmentos
        2. calcula un embedding por fragmento en local (Ollama, bge-m3) y los guarda en `fragmento`
        3. compara el vector del documento con el perfil de cada departamento y crea una
           `propuesta_destino` (o la deja sin departamento si la diferencia es mínima: «revísala»)

    decidir(conn, propuesta_id, usuario_id, departamento_id)   ← el usuario confirma o corrige
    actualizar_perfiles(conn)                                   ← aprende de lo confirmado

El perfil de un departamento es la media de los documentos que se le han confirmado más su
descripción (para el arranque en frío, cuando aún no hay historial). `buscar()` sirve para
que el modelo de texto recupere los fragmentos más parecidos a una pregunta (RAG).
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import psycopg

from . import config
from .extraer import extraer

# Descripción de cada departamento: el perfil de partida antes de tener confirmaciones.
DESCRIPCION = {
    "EXP": "Explotació: volum d'aigua subministrada als consorciats en alta, cabals, punts de "
           "lliurament, dipòsits, sequera, cabal captat de l'Ebre i concessió, comparativa "
           "interanual per comarca, municipi i mes.",
    "QUA": "Qualitat de l'aigua: analítiques als punts de lliurament, paràmetres del RD 3/2023, "
           "clor lliure residual, terbolesa, pH, E. coli, trihalometans, compliment i valors "
           "fora de límit, notificació al Sinac.",
    "ECO": "Econòmic: facturació als consorciats, m³ facturats, tarifa en euros per m³, imports, "
           "pressupost, cartera d'inversions i obres, execució econòmica dels projectes.",
    "ENE": "Energia: consum elèctric en kWh de l'ETAP i de les estacions de bombament, "
           "eficiència energètica en kWh per m³ subministrat, instal·lacions i plaques solars.",
    "DIR": "Direcció: memòria anual, resum de tota l'activitat del consorci, indicadors generals "
           "de subministrament, facturació, energia, qualitat i inversions per a l'Assemblea "
           "General i la Junta de Govern.",
    "SIS": "Sistemes: usuaris, permisos i rols de l'aplicació, telecontrol, SAGEDCAT, dades, "
           "integracions i manteniment informàtic.",
    # Sin «inversions»: sin muestras propias, Obres se quedaba los informes de inversiones de
    # Econòmic (11,5 % de propuestas erróneas en frío). Ver docs/enrutado-medidas.md.
    "OBR": "Obres: direcció i execució de les obres sobre el terreny, licitacions i contractes "
           "d'obra, seguiment tècnic, replanteig, manteniment de canonades, dipòsits i estacions.",
}


# ---------------------------------------------------------------------------
# Modelos de embeddings
# ---------------------------------------------------------------------------
def _normaliza(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    return m / np.where(n == 0, 1, n)


class Ollama:
    """Embeddings en local con Ollama (por defecto bge-m3, 1024 dimensiones)."""

    def __init__(self, modelo: str = config.EMBED_MODELO, url: str = config.OLLAMA_URL,
                 lote: int = 32):
        self.modelo, self.url, self.lote = modelo, url.rstrip("/"), lote

    def embed(self, textos: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(textos), self.lote):
            cuerpo = json.dumps({"model": self.modelo, "input": textos[i:i + self.lote],
                                 "truncate": True}).encode()
            req = urllib.request.Request(f"{self.url}/api/embed", data=cuerpo,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=300) as r:
                out += json.loads(r.read())["embeddings"]
        m = np.asarray(out, dtype=np.float32)
        if m.shape[1] != config.EMBED_DIM:
            raise ValueError(f"{self.modelo} da {m.shape[1]} dimensiones; el esquema espera "
                             f"{config.EMBED_DIM} (FDD_EMBED_DIM y vector(n) en 030_vectorizacion.sql)")
        return _normaliza(m)


class Hashing:
    """Embeddings deterministas por bolsa de palabras (sin modelo). Solo para tests."""

    modelo = "hashing-test"

    def embed(self, textos: list[str]) -> np.ndarray:
        m = np.zeros((len(textos), config.EMBED_DIM), dtype=np.float32)
        for i, t in enumerate(textos):
            for w in re.findall(r"\w+", t.lower()):
                h = int(hashlib.md5(w.encode()).hexdigest(), 16)
                m[i, h % config.EMBED_DIM] += 1 if (h >> 20) & 1 else -1
        return _normaliza(m)


def _vec(v: np.ndarray) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def _arr(s: str) -> np.ndarray:
    return np.asarray(json.loads(s), dtype=np.float32)


# ---------------------------------------------------------------------------
# Vectorizar
# ---------------------------------------------------------------------------
def ruta_archivo(conn: psycopg.Connection, archivo_id: int) -> Path:
    fila = conn.execute("""SELECT c.ruta, a.nombre_archivo FROM archivo a
                           JOIN carpeta c ON c.id = a.carpeta_id WHERE a.id = %s""",
                        (archivo_id,)).fetchone()
    if fila is None:
        raise LookupError(f"No existe el archivo {archivo_id}")
    return Path(fila[0]) / fila[1]


def vectorizar(conn: psycopg.Connection, archivo_id: int, emb=None) -> int:
    """Trocea y vectoriza una exportación. Sustituye los fragmentos que tuviera."""
    emb = emb or Ollama()
    frags = extraer(ruta_archivo(conn, archivo_id))
    if not frags:
        raise ValueError(f"La exportación {archivo_id} no tiene texto que vectorizar")
    vecs = emb.embed([t for _, t in frags])
    conn.execute("DELETE FROM fragmento WHERE archivo_id = %s", (archivo_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO fragmento (archivo_id, orden, tipo, texto, embedding, modelo_embedding) "
            "VALUES (%s, %s, %s, %s, %s::vector, %s)",
            [(archivo_id, i, tipo, texto, _vec(v), emb.modelo)
             for i, ((tipo, texto), v) in enumerate(zip(frags, vecs))])
    return len(frags)


def vector_documento(conn: psycopg.Connection, archivo_id: int) -> np.ndarray:
    fila = conn.execute("SELECT avg(embedding)::text FROM fragmento WHERE archivo_id = %s",
                        (archivo_id,)).fetchone()
    if fila[0] is None:
        raise LookupError(f"La exportación {archivo_id} no está vectorizada")
    return _normaliza(_arr(fila[0]))


# ---------------------------------------------------------------------------
# Perfiles de departamento
# ---------------------------------------------------------------------------
def actualizar_perfiles(conn: psycopg.Connection, emb=None) -> dict[str, int]:
    """Recalcula el perfil de cada departamento: descripción + documentos confirmados."""
    emb = emb or Ollama()
    deps = conn.execute("SELECT id, codigo FROM departamento ORDER BY id").fetchall()
    desc = emb.embed([DESCRIPCION.get(cod, cod) for _, cod in deps])
    docs = conn.execute("""
        SELECT pd.departamento_final_id, avg(f.embedding)::text
        FROM propuesta_destino pd JOIN fragmento f ON f.archivo_id = pd.archivo_id
        WHERE pd.estado <> 'propuesto'
        GROUP BY pd.archivo_id, pd.departamento_final_id""").fetchall()
    out = {}
    for (dep_id, cod), d in zip(deps, desc):
        propios = [_normaliza(_arr(v)) for dep, v in docs if dep == dep_id]
        perfil = _normaliza(np.sum([d, *propios], axis=0))
        conn.execute("""
            INSERT INTO departamento_perfil (departamento_id, embedding, modelo_embedding, n_muestras)
            VALUES (%s, %s::vector, %s, %s)
            ON CONFLICT (departamento_id) DO UPDATE
               SET embedding = EXCLUDED.embedding, modelo_embedding = EXCLUDED.modelo_embedding,
                   n_muestras = EXCLUDED.n_muestras, actualizado_en = now()""",
                     (dep_id, _vec(perfil), emb.modelo, len(propios)))
        out[cod] = len(propios)
    return out


# ---------------------------------------------------------------------------
# Proponer y decidir
# ---------------------------------------------------------------------------
@dataclass
class Propuesta:
    id: int
    archivo_id: int
    departamento: str | None       # código, o None = «revísala»
    puntuacion: float
    margen: float
    puntuaciones: dict[str, float]


def puntuar(doc: np.ndarray, perfiles: dict[str, np.ndarray]) -> dict[str, float]:
    return dict(sorted(((cod, float(doc @ v)) for cod, v in perfiles.items()),
                       key=lambda x: -x[1]))


def proponer(conn: psycopg.Connection, archivo_id: int,
             margen_minimo: float = config.MARGEN_MINIMO) -> Propuesta:
    """Crea la propuesta de destino de una exportación ya vectorizada.

    Si ya había una propuesta abierta, la sustituye. Las decididas no se tocan.
    """
    perfiles = {cod: _arr(v) for cod, v in conn.execute(
        "SELECT d.codigo, p.embedding::text FROM departamento_perfil p "
        "JOIN departamento d ON d.id = p.departamento_id")}
    if not perfiles:
        raise LookupError("No hay perfiles de departamento: ejecuta actualizar_perfiles()")
    punt = puntuar(vector_documento(conn, archivo_id), perfiles)
    (top, s1), (_, s2) = list(punt.items())[:2]
    margen = s1 - s2
    elegido = top if margen >= margen_minimo else None
    conn.execute("DELETE FROM propuesta_destino WHERE archivo_id = %s AND estado = 'propuesto'",
                 (archivo_id,))
    pid = conn.execute("""
        INSERT INTO propuesta_destino (archivo_id, departamento_propuesto_id, puntuacion, detalle)
        VALUES (%s, (SELECT id FROM departamento WHERE codigo = %s), %s, %s) RETURNING id""",
                       (archivo_id, elegido, round(s1, 4),
                        json.dumps({"puntuaciones": {k: round(v, 4) for k, v in punt.items()},
                                    "margen": round(margen, 4)}))).fetchone()[0]
    return Propuesta(pid, archivo_id, elegido, s1, margen, punt)


def procesar_exportacion(conn: psycopg.Connection, archivo_id: int, emb=None) -> Propuesta:
    """Lo que hay que llamar justo después de exportar: vectoriza y propone destino."""
    vectorizar(conn, archivo_id, emb)
    return proponer(conn, archivo_id)


def decidir(conn: psycopg.Connection, propuesta_id: int, usuario_id: str, departamento: str) -> str:
    """El usuario elige el departamento final: si coincide con el propuesto, «confirmado»;
    si no (o la propuesta estaba en blanco), «corregido». Devuelve el estado."""
    propuesto = conn.execute("""
        SELECT d.codigo FROM propuesta_destino p LEFT JOIN departamento d
          ON d.id = p.departamento_propuesto_id WHERE p.id = %s""", (propuesta_id,)).fetchone()
    if propuesto is None:
        raise LookupError(f"No existe la propuesta {propuesta_id}")
    if conn.execute("SELECT 1 FROM departamento WHERE codigo = %s", (departamento,)).fetchone() is None:
        raise LookupError(f"No existe el departamento {departamento}")
    estado = "confirmado" if propuesto[0] == departamento else "corregido"
    conn.execute("""
        UPDATE propuesta_destino
           SET estado = %s, confirmado_por = %s, confirmado_en = now(),
               departamento_final_id = (SELECT id FROM departamento WHERE codigo = %s)
         WHERE id = %s""", (estado, usuario_id, departamento, propuesta_id))
    return estado


# ---------------------------------------------------------------------------
# Búsqueda para el modelo de texto (RAG)
# ---------------------------------------------------------------------------
def buscar(conn: psycopg.Connection, pregunta: str, k: int = 5, emb=None,
           departamento: str | None = None) -> list[tuple[int, str, float]]:
    """Los `k` fragmentos más parecidos a la pregunta: (archivo_id, texto, similitud)."""
    emb = emb or Ollama()
    q = _vec(emb.embed([pregunta])[0])
    filtro, args = "", []
    if departamento:
        filtro = """WHERE f.archivo_id IN (
                      SELECT archivo_id FROM propuesta_destino pd JOIN departamento d
                        ON d.id = coalesce(pd.departamento_final_id, pd.departamento_propuesto_id)
                       WHERE d.codigo = %s)"""
        args = [departamento]
    return conn.execute(f"""
        SELECT f.archivo_id, f.texto, 1 - (f.embedding <=> %s::vector)
        FROM fragmento f {filtro}
        ORDER BY f.embedding <=> %s::vector LIMIT %s""", [q, *args, q, k]).fetchall()


# ---------------------------------------------------------------------------
# Evaluación
# ---------------------------------------------------------------------------
def evaluar(conn: psycopg.Connection, emb=None, margen_minimo: float = config.MARGEN_MINIMO,
            verdad: dict[int, str] | None = None) -> dict:
    """Validación «dejando uno fuera»: para cada exportación decidida, recalcula los perfiles
    sin ella y comprueba si se habría propuesto su departamento final.

    `verdad` permite evaluar contra otra etiqueta (p. ej. el departamento de la plantilla).
    """
    emb = emb or Ollama()
    deps = conn.execute("SELECT id, codigo FROM departamento ORDER BY id").fetchall()
    desc = dict(zip([c for _, c in deps], emb.embed([DESCRIPCION.get(c, c) for _, c in deps])))
    filas = conn.execute("""
        SELECT pd.archivo_id, d.codigo, avg(f.embedding)::text
        FROM propuesta_destino pd JOIN departamento d ON d.id = pd.departamento_final_id
        JOIN fragmento f ON f.archivo_id = pd.archivo_id
        WHERE pd.estado <> 'propuesto' GROUP BY pd.archivo_id, d.codigo""").fetchall()
    if verdad:
        filas = [(a, verdad.get(a, c), v) for a, c, v in filas]
    docs = [(a, c, _normaliza(_arr(v))) for a, c, v in filas]
    sumas = {c: desc[c].copy() for c in desc}
    for _, c, v in docs:
        sumas[c] += v
    aciertos = revisar = 0
    confusion: dict[str, dict[str, int]] = {}
    for _, c, v in docs:
        perfiles = {k: _normaliza(s - v if k == c else s) for k, s in sumas.items()}
        punt = list(puntuar(v, perfiles).items())
        (top, s1), (_, s2) = punt[:2]
        pred = top if s1 - s2 >= margen_minimo else "revísala"
        revisar += pred == "revísala"
        aciertos += pred == c
        confusion.setdefault(c, {}).setdefault(pred, 0)
        confusion[c][pred] += 1
    n = len(docs)
    decididas = n - revisar
    return {"exportaciones": n,
            "acierto_global": round(aciertos / n, 4) if n else None,
            "acierto_sobre_propuestas": round(aciertos / decididas, 4) if decididas else None,
            "revisala": revisar, "confusion": confusion}
