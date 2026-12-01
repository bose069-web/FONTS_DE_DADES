"""Exportaciones de muestra: informes de cada plantilla exportados a PDF, Excel y Word.

Simulan lo que hará la aplicación en F8 (informe → versión → archivo exportado) para tener
documentos reales con los que probar la vectorización y el enrutado. La etiqueta correcta
de cada exportación es el departamento de su plantilla.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from . import config
from .exportar import exportar
from .informes import calcular
from .sinteticos import meses

# Exportaciones por plantilla (≈ volumen real: las mensuales salen más)
REPARTO = {"SUBM": 10, "SEQ": 6, "QUAL": 10, "FACT": 8, "ENER": 8, "INV": 6, "MEM": 4}
FORMATOS = ["pdf", "xlsx", "docx"]
COMARCAS = ["TGN", "BCA", "ACA", "BPE", "CBA", "PRI", "BEB"]


@dataclass
class Muestra:
    archivo_id: int
    plantilla: str
    departamento: str          # etiqueta correcta
    autor_id: str
    ruta: Path


def _periodo(rnd: random.Random, periodicidad: str, ultimos: list[date]) -> tuple[date, date]:
    if periodicidad == "mensual":
        m = rnd.choice(ultimos[12:])                         # con año anterior para comparar
        return m, m
    if periodicidad == "trimestral":
        trimestres = [m for m in ultimos if m.month % 3 == 1 and date(m.year, m.month + 2, 1) <= ultimos[-1]]
        m = rnd.choice(trimestres)
        return m, date(m.year, m.month + 2, 1)
    # anual / eventual: el último año completo o lo que va del año en curso
    ult = ultimos[-1]
    return rnd.choice([(date(ult.year - 1, 1, 1), date(ult.year - 1, 12, 1)),
                       (date(ult.year, 1, 1), ult)])


def _filtros(rnd: random.Random, plantilla: str) -> tuple[dict, str | None]:
    filtros, agrupacion = {}, None
    if plantilla in ("SUBM", "FACT", "QUAL", "INV") and rnd.random() < 0.4:
        filtros["comarcas"] = sorted(rnd.sample(COMARCAS, rnd.randint(1, 3)))
    if plantilla in ("SUBM", "FACT", "QUAL") and rnd.random() < 0.25:
        filtros["tipo"] = rnd.choice(["municipio", "industria"])
    if plantilla in ("SUBM", "FACT"):
        agrupacion = rnd.choice(["comarca", "tipo", "mes", "consorciado"])
    return filtros, agrupacion


def _carpeta(conn: psycopg.Connection, usuario_id: str, nombre: str) -> tuple[int, Path]:
    ruta = config.DIR_VAR / "carpetas" / nombre
    ruta.mkdir(parents=True, exist_ok=True)
    cid = conn.execute("""
        INSERT INTO carpeta (usuario_id, ruta) VALUES (%s, %s)
        ON CONFLICT (usuario_id, ruta) DO UPDATE SET activa = true RETURNING id""",
                       (usuario_id, str(ruta))).fetchone()[0]
    return cid, ruta


def generar(conn: psycopg.Connection, reparto: dict[str, int] | None = None,
            semilla: int = 2026) -> list[Muestra]:
    rnd = random.Random(semilla)
    ultimos = meses(*conn.execute(
        "SELECT max(periodo), count(DISTINCT periodo)::int FROM suministro").fetchone())
    plantillas = {cod: (pid, per, dep) for cod, pid, per, dep in conn.execute("""
        SELECT p.codigo, p.id, p.periodicidad, d.codigo FROM plantilla_informe p
        JOIN departamento d ON d.id = p.departamento_id""")}
    autores: dict[str, list[tuple[str, str]]] = {}
    for uid, nombre, dep in conn.execute("""
            SELECT u.id::text, u.nombre, d.codigo FROM usuario u
            JOIN departamento d ON d.id = u.departamento_id
            JOIN usuario_rol r ON r.usuario_id = u.id AND r.rol = 'redactor' ORDER BY u.nombre"""):
        autores.setdefault(dep, []).append((uid, nombre))

    out = []
    for cod, n in (reparto or REPARTO).items():
        pid, periodicidad, dep = plantillas[cod]
        for _ in range(n):
            uid, nombre = rnd.choice(autores[dep])
            ini, fin = _periodo(rnd, periodicidad, ultimos)
            filtros, agrupacion = _filtros(rnd, cod)
            formato = rnd.choice(FORMATOS)
            tabla = calcular(conn, cod, ini, fin, filtros, agrupacion, rnd)

            inf = conn.execute("""INSERT INTO informe (plantilla_id, autor_id, periodo_inicio, periodo_fin)
                                  VALUES (%s, %s, %s, %s) RETURNING id""", (pid, uid, ini, fin)).fetchone()[0]
            ver = conn.execute("""
                INSERT INTO version_informe (informe_id, numero, filtros, agrupacion, resumen,
                                             resumen_generado_por)
                VALUES (%s, 1, %s, %s, %s, 'plantilla') RETURNING id""",
                               (inf, Jsonb(filtros), agrupacion, "\n\n".join(tabla.resumen))).fetchone()[0]

            carpeta_id, dir_carpeta = _carpeta(conn, uid, nombre.split()[0].lower())
            fichero = f"{cod}_{ini:%Y-%m}_{inf:04d}.{formato}"
            ruta = exportar(tabla, dir_carpeta / fichero, formato)
            aid = conn.execute("""
                INSERT INTO archivo (carpeta_id, nombre_archivo, hash, periodo, tipo)
                VALUES (%s, %s, %s, %s, 'exportacion') RETURNING id""",
                               (carpeta_id, fichero, hashlib.sha256(ruta.read_bytes()).hexdigest(),
                                ini)).fetchone()[0]
            conn.execute("INSERT INTO exportacion (archivo_id, version_id, formato) VALUES (%s, %s, %s)",
                         (aid, ver, formato))
            out.append(Muestra(aid, cod, dep, uid, ruta))
    return out


def etiquetas(conn: psycopg.Connection) -> dict[int, str]:
    """Departamento correcto de cada exportación (el de la plantilla del informe)."""
    return dict(conn.execute("""
        SELECT e.archivo_id, d.codigo FROM exportacion e
        JOIN version_informe v ON v.id = e.version_id JOIN informe i ON i.id = v.informe_id
        JOIN plantilla_informe p ON p.id = i.plantilla_id
        JOIN departamento d ON d.id = p.departamento_id""").fetchall())
