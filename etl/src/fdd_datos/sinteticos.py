"""Datos sintéticos del CAT: consorciados, puntos de entrega, suministro, facturación,
energía, calidad e inversiones.

Todo es inventado pero con las proporciones del dossier (pendientes de validar con el
cliente): ~70 municipios y 27 industrias, 74–78 hm³/año, 67 % municipal y 33 % industrial,
picos de verano en la costa, tarifa de 0,56 €/m³ en 2026. Los nombres de los municipios
son reales (geografía pública); sus poblaciones y consumos, no. Las industrias son
ficticias. Con la misma semilla sale siempre lo mismo.
"""

from __future__ import annotations

import calendar
import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

import psycopg

# hm³ por año natural (consumo de los consorciados según el dossier; 2026 estimado)
OBJETIVO_HM3 = {2023: 77.7, 2024: 74.4, 2025: 77.4, 2026: 77.0, 2027: 77.5}
CUOTA_MUNICIPAL = 0.67
TARIFA_EUR_M3 = {2023: 0.5290, 2024: 0.5390, 2025: 0.5495, 2026: 0.5604, 2027: 0.5700}

# (nombre, comarca, tamaño) tamaño: G grande, M mediano, P pequeño · C = costa (pico de verano)
MUNICIPIOS = [
    ("Tarragona", "TGN", "G"), ("Salou", "TGN", "MC"), ("Vila-seca", "TGN", "MC"),
    ("Torredembarra", "TGN", "MC"), ("Altafulla", "TGN", "PC"), ("Constantí", "TGN", "P"),
    ("la Canonja", "TGN", "P"), ("el Morell", "TGN", "P"), ("la Pobla de Mafumet", "TGN", "P"),
    ("Vilallonga del Camp", "TGN", "P"), ("la Secuita", "TGN", "P"), ("Perafort", "TGN", "P"),
    ("el Catllar", "TGN", "P"), ("Creixell", "TGN", "PC"), ("Roda de Berà", "TGN", "PC"),
    ("la Riera de Gaià", "TGN", "P"), ("Renau", "TGN", "P"), ("la Nou de Gaià", "TGN", "P"),
    ("Salomó", "TGN", "P"), ("els Pallaresos", "TGN", "P"), ("la Pobla de Montornès", "TGN", "P"),
    ("Vespella de Gaià", "TGN", "P"),
    ("Reus", "BCA", "G"), ("Cambrils", "BCA", "MC"), ("Mont-roig del Camp", "BCA", "MC"),
    ("Riudoms", "BCA", "P"), ("Vandellòs i l'Hospitalet de l'Infant", "BCA", "PC"),
    ("Castellvell del Camp", "BCA", "P"), ("l'Aleixar", "BCA", "P"), ("Almoster", "BCA", "P"),
    ("Botarell", "BCA", "P"), ("Maspujols", "BCA", "P"), ("Riudecanyes", "BCA", "P"),
    ("Riudecols", "BCA", "P"), ("Vinyols i els Arcs", "BCA", "P"), ("Montbrió del Camp", "BCA", "P"),
    ("les Borges del Camp", "BCA", "P"), ("Alforja", "BCA", "P"), ("Duesaigües", "BCA", "P"),
    ("Valls", "ACA", "M"), ("Alcover", "ACA", "P"), ("Alió", "ACA", "P"),
    ("el Pla de Santa Maria", "ACA", "P"), ("Vallmoll", "ACA", "P"), ("Puigpelat", "ACA", "P"),
    ("la Masó", "ACA", "P"), ("el Milà", "ACA", "P"), ("Bràfim", "ACA", "P"),
    ("Nulles", "ACA", "P"), ("Vilabella", "ACA", "P"),
    ("el Vendrell", "BPE", "MC"), ("Calafell", "BPE", "MC"), ("Cunit", "BPE", "MC"),
    ("l'Arboç", "BPE", "P"), ("Banyeres del Penedès", "BPE", "P"), ("Llorenç del Penedès", "BPE", "P"),
    ("Bellvei", "BPE", "P"), ("la Bisbal del Penedès", "BPE", "P"), ("Santa Oliva", "BPE", "P"),
    ("Albinyana", "BPE", "P"),
    ("Montblanc", "CBA", "P"), ("l'Espluga de Francolí", "CBA", "P"),
    ("Falset", "PRI", "P"),
    ("l'Ampolla", "BEB", "PC"), ("l'Ametlla de Mar", "BEB", "PC"), ("el Perelló", "BEB", "P"),
    ("Camarles", "BEB", "P"), ("l'Aldea", "BEB", "P"),
    ("la Selva del Camp", "BCA", "P"), ("Vilaplana", "BCA", "P"),
]

# Industrias ficticias: polígono químico norte y sur, y algunas plantas en el Camp
INDUSTRIAS = (
    [(f"Planta química Polígon Nord {i:02d}", "TGN") for i in range(1, 11)]
    + [(f"Planta química Polígon Sud {i:02d}", "TGN") for i in range(1, 12)]
    + [(f"Planta alimentària Alt Camp {i:02d}", "ACA") for i in range(1, 4)]
    + [(f"Planta logística Baix Camp {i:02d}", "BCA") for i in range(1, 4)]
)

CENTRO_COMARCA = {"TGN": (41.12, 1.25), "BCA": (41.15, 1.05), "ACA": (41.29, 1.25),
                  "BPE": (41.22, 1.55), "CBA": (41.38, 1.16), "PRI": (41.10, 0.82),
                  "BEB": (40.85, 0.70)}

# kWh por m³ total del sistema, por instalación
KWH_M3 = {"ETAP de l'Ampolla": 0.12, "Bombament de l'Ampolla": 0.55, "Bombament del Camp": 0.18,
          "Dipòsit del Vendrell": 0.010, "Dipòsit de Cunit": 0.006, "Dipòsit de Vila-seca": 0.008}

# Analíticas: (parámetro, cuántas al mes, meses en que se toma o None = todos)
ANALITICAS = [("Clor lliure residual", 2, None), ("Terbolesa", 2, None), ("pH", 1, None),
              ("Conductivitat", 1, None), ("E. coli", 1, None), ("Clorurs", 1, None),
              ("Trihalometans", 1, (1, 4, 7, 10)), ("Nitrats", 1, (1, 4, 7, 10))]

PROYECTOS = [
    ("Renovació de la canonada principal · tram Ampolla–Camarles", "BEB", 7_800_000),
    ("Millora dels filtres de l'ETAP de l'Ampolla", "BEB", 4_200_000),
    ("Nou dipòsit de regulació de Vila-seca", "TGN", 3_100_000),
    ("Telecontrol i SAGEDCAT · fase 2", "TGN", 1_600_000),
    ("Ramal del Baix Priorat · estudi i projecte", "PRI", 450_000),
    ("Connexió d'Alió a la xarxa en alta", "ACA", 980_000),
    ("Substitució de bombes · Bombament del Camp", "BCA", 2_300_000),
    ("Reforç del subministrament a Cunit i Calafell", "BPE", 2_750_000),
    ("Ramal Mont-roig del Camp–Colldejou", "BCA", 1_900_000),
    ("Plaques solars a l'ETAP de l'Ampolla", "BEB", 1_250_000),
    ("Renovació de vàlvules · Conca de Barberà", "CBA", 620_000),
    ("Sectorització i detecció de fuites · Baix Penedès", "BPE", 840_000),
]


@dataclass
class Resumen:
    consorciados: int = 0
    municipios: int = 0
    industrias: int = 0
    puntos: int = 0
    suministro: int = 0
    facturacion: int = 0
    energia: int = 0
    analiticas: int = 0
    proyectos: int = 0
    hm3_por_anio: dict = field(default_factory=dict)


def meses(hasta: date, n: int) -> list[date]:
    """Los `n` meses que acaban en `hasta` (primer día de cada mes), en orden."""
    y, m = hasta.year, hasta.month
    out = []
    for _ in range(n):
        out.append(date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def _poblacion(rnd: random.Random, tam: str) -> int:
    if tam.startswith("G"):
        return rnd.randint(95_000, 140_000)
    if tam.startswith("M"):
        return rnd.randint(12_000, 40_000)
    return int(math.exp(rnd.uniform(math.log(400), math.log(9_000))))


def _estacional(mes: int, amplitud: float) -> float:
    """Factor de consumo del mes: máximo a finales de julio, mínimo en enero."""
    return 1 + amplitud * math.cos(2 * math.pi * (mes - 7.5) / 12)


def generar(conn: psycopg.Connection, hasta: date = date(2026, 10, 1), n_meses: int = 24,
            semilla: int = 2026) -> Resumen:
    """Borra los datos del CAT y los vuelve a generar. No toca la parte de la aplicación."""
    rnd = random.Random(semilla)
    periodos = meses(hasta, n_meses)
    res = Resumen()

    conn.execute("TRUNCATE suministro, facturacion, consumo_energia, analitica, "
                 "punto_entrega, consorciado, proyecto_inversion RESTART IDENTITY CASCADE")
    comarca = dict(conn.execute("SELECT codigo, id FROM comarca").fetchall())

    # --- consorciados --------------------------------------------------------
    consorciados = []   # dict: id, tipo, comarca, peso, amplitud
    for nombre, com, tam in MUNICIPIOS:
        pob = _poblacion(rnd, tam)
        amp = 0.32 if "C" in tam else 0.07
        consorciados.append({"nombre": nombre, "tipo": "municipio", "comarca": com,
                             "poblacion": pob, "peso": pob * rnd.uniform(0.85, 1.15),
                             "amplitud": amp, "tam": tam})
    for nombre, com in INDUSTRIAS:
        consorciados.append({"nombre": nombre, "tipo": "industria", "comarca": com,
                             "poblacion": None, "peso": math.exp(rnd.gauss(0, 0.8)),
                             "amplitud": 0.0, "tam": "I"})

    # Volumen mensual de cada consorciado
    vol: dict[tuple[int, date], float] = {}
    for tipo, cuota in (("municipio", CUOTA_MUNICIPAL), ("industria", 1 - CUOTA_MUNICIPAL)):
        grupo = [i for i, c in enumerate(consorciados) if c["tipo"] == tipo]
        # estacionalidad agregada del grupo, normalizada a media 1 en el año
        agregado = {m: sum(consorciados[i]["peso"] * _estacional(m, consorciados[i]["amplitud"])
                           for i in grupo) for m in range(1, 13)}
        media = sum(agregado.values()) / 12
        for p in periodos:
            objetivo = OBJETIVO_HM3[p.year] * 1e6 * cuota / 12 * agregado[p.month] / media
            for i in grupo:
                c = consorciados[i]
                parte = c["peso"] * _estacional(p.month, c["amplitud"]) / agregado[p.month]
                vol[(i, p)] = objetivo * parte * rnd.uniform(0.97, 1.03)

    anual_esperado = {i: sum(v for (j, _), v in vol.items() if j == i) * 12 / n_meses
                      for i in range(len(consorciados))}
    for i, c in enumerate(consorciados):
        c["id"] = conn.execute(
            "INSERT INTO consorciado (comarca_id, nombre, tipo, poblacion, dotacion_m3_anio) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (comarca[c["comarca"]], c["nombre"], c["tipo"], c["poblacion"],
             round(anual_esperado[i] * 1.15, -2))).fetchone()[0]
    res.consorciados = len(consorciados)
    res.municipios = sum(c["tipo"] == "municipio" for c in consorciados)
    res.industrias = res.consorciados - res.municipios

    # --- puntos de entrega ---------------------------------------------------
    puntos = []   # (punto_id, indice consorciado, cuota)
    for i, c in enumerate(consorciados):
        n = 3 if c["tam"].startswith("G") else 2 if c["tam"].startswith("M") else 1
        cuotas = [rnd.uniform(0.6, 1.4) for _ in range(n)]
        total = sum(cuotas)
        lat0, lon0 = CENTRO_COMARCA[c["comarca"]]
        for k in range(n):
            sufijo = f" {k + 1}" if n > 1 else ""
            pid = conn.execute(
                "INSERT INTO punto_entrega (consorciado_id, nombre, deposito, lat, lon) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (c["id"], f"PL {c['nombre']}{sufijo}", f"Dipòsit {c['nombre']}{sufijo}",
                 round(lat0 + rnd.uniform(-0.06, 0.06), 6),
                 round(lon0 + rnd.uniform(-0.06, 0.06), 6))).fetchone()[0]
            puntos.append((pid, i, cuotas[k] / total))
    res.puntos = len(puntos)

    # --- suministro y facturación -----------------------------------------------
    with conn.cursor() as cur:
        with cur.copy("COPY suministro (punto_id, periodo, volumen_m3, caudal_medio_m3s) "
                      "FROM STDIN") as cp:
            for p in periodos:
                segundos = calendar.monthrange(p.year, p.month)[1] * 86400
                for pid, i, cuota in puntos:
                    v = round(vol[(i, p)] * cuota, 2)
                    cp.write_row((pid, p, v, round(v / segundos, 5)))
                    res.suministro += 1
        # se factura lo suministrado (suma de los puntos, ya redondeada)
        cur.execute("""
            INSERT INTO facturacion (periodo, consorciado_id, m3_facturados, tarifa_eur_m3)
            SELECT s.periodo, pe.consorciado_id, sum(s.volumen_m3), t.tarifa
            FROM suministro s
            JOIN punto_entrega pe ON pe.id = s.punto_id
            JOIN (SELECT unnest(%s::int[]) AS anio, unnest(%s::numeric[]) AS tarifa) t
              ON t.anio = extract(year FROM s.periodo)
            GROUP BY s.periodo, pe.consorciado_id, t.tarifa""",
                    (list(TARIFA_EUR_M3), list(TARIFA_EUR_M3.values())))
        res.facturacion = cur.rowcount

    # --- energía -----------------------------------------------------------------
    instalacion = dict(conn.execute("SELECT nombre, id FROM instalacion").fetchall())
    total_mes = {p: sum(v for (_, q), v in vol.items() if q == p) for p in periodos}
    with conn.cursor() as cur:
        with cur.copy("COPY consumo_energia (periodo, instalacion_id, kwh) FROM STDIN") as cp:
            for p in periodos:
                verano = 1.03 if p.month in (7, 8) else 1.0
                for nombre, ratio in KWH_M3.items():
                    kwh = total_mes[p] * ratio * verano * rnd.uniform(0.96, 1.04)
                    cp.write_row((p, instalacion[nombre], round(kwh, 2)))
                    res.energia += 1

    # --- calidad -----------------------------------------------------------------
    parametro = dict(conn.execute("SELECT nombre, id FROM parametro_calidad").fetchall())

    def valor(nombre: str) -> float:
        fuera = rnd.random() < 0.01
        match nombre:
            case "Clor lliure residual":
                return round(rnd.uniform(0.08, 0.18) if fuera else min(0.98, max(0.21, rnd.gauss(0.55, 0.15))), 2)
            case "Terbolesa":
                return round(rnd.uniform(1.1, 2.5) if fuera else min(0.95, rnd.lognormvariate(-1.3, 0.5)), 2)
            case "pH":
                return round(min(9.4, max(6.6, rnd.gauss(7.8, 0.2))), 2)
            case "Conductivitat":
                return round(rnd.gauss(950, 120))
            case "E. coli":
                return rnd.randint(1, 3) if rnd.random() < 0.003 else 0
            case "Clorurs":
                return round(min(245, rnd.gauss(140, 25)), 1)
            case "Trihalometans":
                return round(rnd.uniform(102, 130) if fuera else min(98, max(5, rnd.gauss(45, 15))), 1)
            case "Nitrats":
                return round(max(0.5, rnd.gauss(6, 2)), 1)
        raise ValueError(nombre)

    with conn.cursor() as cur:
        with cur.copy("COPY analitica (punto_id, parametro_id, fecha, valor, cumple, laboratorio) "
                      "FROM STDIN") as cp:
            for p in periodos:
                dias = calendar.monthrange(p.year, p.month)[1]
                for pid, _, _ in puntos:
                    for nombre, veces, meses_toma in ANALITICAS:
                        if meses_toma and p.month not in meses_toma:
                            continue
                        for _ in range(veces):
                            fecha = datetime(p.year, p.month, rnd.randint(1, dias), rnd.randint(7, 14),
                                             tzinfo=timezone.utc)
                            lab = "Laboratori CAT" if rnd.random() < 0.85 else "Laboratori extern"
                            # `cumple` lo recalcula el trigger de la BD (COPY también lo dispara)
                            cp.write_row((pid, parametro[nombre], fecha, valor(nombre), True, lab))
                            res.analiticas += 1

    # --- inversiones -------------------------------------------------------------
    for nombre, com, presupuesto in PROYECTOS:
        avance = round(rnd.uniform(5, 100), 2)
        ejecutado = round(presupuesto * avance / 100 * rnd.uniform(0.9, 1.08), 2)
        conn.execute("INSERT INTO proyecto_inversion (comarca_id, nombre, presupuesto_eur, "
                     "ejecutado_eur, avance_pct) VALUES (%s, %s, %s, %s, %s)",
                     (comarca[com], nombre, presupuesto, ejecutado, avance))
    res.proyectos = len(PROYECTOS)

    for anio, hm3 in conn.execute(
            "SELECT extract(year FROM periodo)::int, round(sum(volumen_m3) / 1e6, 2) "
            "FROM suministro GROUP BY 1 ORDER BY 1"):
        res.hm3_por_anio[anio] = float(hm3)
    return res
