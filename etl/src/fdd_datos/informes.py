"""Cálculo de las tablas de cada plantilla y su resumen.

Las cifras las calcula el código (SQL); el resumen es texto armado con esas cifras, así que
cada número del resumen está en la tabla. Aquí sirve para generar exportaciones de muestra
con las que probar la vectorización; el backend puede reutilizar las consultas.

Filtros admitidos (todos opcionales): {"comarcas": ["TGN", ...], "tipo": "municipio"|"industria"}.
Agrupaciones de Subministrament y Facturació: "comarca", "tipo", "mes", "consorciado".
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date

import psycopg

CONCESION_M3S = 4.0
MESES_CA = ["gener", "febrer", "març", "abril", "maig", "juny", "juliol", "agost",
            "setembre", "octubre", "novembre", "desembre"]


@dataclass
class Tabla:
    titulo: str
    subtitulo: str
    columnas: list[str]
    filas: list[list]
    resumen: list[str]        # párrafos


def fmt(x: float | int | None, dec: int = 0) -> str:
    """Número con formato catalán: 1.234.567,8"""
    if x is None:
        return "–"
    s = f"{x:,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def nombre_periodo(ini: date, fin: date) -> str:
    if ini.month == fin.month and ini.year == fin.year:
        return f"{MESES_CA[ini.month - 1]} de {ini.year}"
    if ini.month == 1 and fin.month == 12 and ini.year == fin.year:
        return f"l'any {ini.year}"
    if (fin.month - ini.month == 2 and ini.year == fin.year and ini.month % 3 == 1):
        ordinal = {1: "1r", 2: "2n", 3: "3r", 4: "4t"}[(ini.month - 1) // 3 + 1]
        return f"el {ordinal} trimestre de {ini.year}"
    return f"{MESES_CA[ini.month - 1]} de {ini.year} a {MESES_CA[fin.month - 1]} de {fin.year}"


def _menos_un_anio(d: date) -> date:
    return date(d.year - 1, d.month, 1)


def _filtro_sql(filtros: dict, alias_c: str = "c", alias_co: str = "co") -> tuple[str, list]:
    sql, args = [], []
    if filtros.get("comarcas"):
        sql.append(f"{alias_co}.codigo = ANY(%s)")
        args.append(filtros["comarcas"])
    if filtros.get("tipo"):
        sql.append(f"{alias_c}.tipo = %s")
        args.append(filtros["tipo"])
    return (" AND " + " AND ".join(sql)) if sql else "", args


def _texto_filtro(conn, filtros: dict) -> str:
    partes = []
    if filtros.get("tipo") == "municipio":
        partes.append("només municipis")
    elif filtros.get("tipo") == "industria":
        partes.append("només indústries")
    if filtros.get("comarcas"):
        noms = [r[0] for r in conn.execute(
            "SELECT nombre FROM comarca WHERE codigo = ANY(%s) ORDER BY nombre", (filtros["comarcas"],))]
        partes.append(", ".join(noms))
    return f" ({'; '.join(partes)})" if partes else ""


def _volumen(conn, ini, fin, filtros, agrupacion: str | None):
    expr = {"comarca": "co.nombre", "tipo": "c.tipo::text", "consorciado": "c.nombre",
            "mes": "to_char(s.periodo, 'YYYY-MM')", None: "'Total'"}[agrupacion]
    where, args = _filtro_sql(filtros)
    return conn.execute(f"""
        SELECT {expr} AS grupo, sum(s.volumen_m3)::float
        FROM suministro s
        JOIN punto_entrega pe ON pe.id = s.punto_id
        JOIN consorciado c ON c.id = pe.consorciado_id
        JOIN comarca co ON co.id = c.comarca_id
        WHERE s.periodo BETWEEN %s AND %s {where}
        GROUP BY 1 ORDER BY 2 DESC""", [ini, fin, *args]).fetchall()


def subministrament(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    agrupacion = agrupacion or "comarca"
    actual = _volumen(conn, ini, fin, filtros, agrupacion)
    anterior = dict(_volumen(conn, _menos_un_anio(ini), _menos_un_anio(fin), filtros, agrupacion))
    total = sum(v for _, v in actual)
    total_ant = sum(anterior.values()) if anterior else None
    nom_col = {"comarca": "Comarca", "tipo": "Tipus de consorciat", "mes": "Mes",
               "consorciado": "Consorciat"}[agrupacion]
    filas = []
    for g, v in actual:
        ant = anterior.get(g)
        var = (v / ant - 1) * 100 if ant else None
        filas.append([g, fmt(v), fmt(v / total * 100, 1), fmt(var, 1)])
    filas.append(["Total", fmt(total), "100,0", fmt((total / total_ant - 1) * 100, 1) if total_ant else "–"])
    per = nombre_periodo(ini, fin)
    filtro = _texto_filtro(conn, filtros)
    top_g, top_v = actual[0]
    p1 = rnd.choice([
        f"Durant {per} el CAT va subministrar {fmt(total / 1e6, 2)} hm³ als consorciats{filtro}.",
        f"El volum d'aigua subministrada en alta {per} va ser de {fmt(total / 1e6, 2)} hm³{filtro}.",
    ])
    p2 = f"{top_g} concentra el {fmt(top_v / total * 100, 1)} % del volum subministrat."
    if total_ant:
        var = (total / total_ant - 1) * 100
        p3 = (f"Respecte al mateix període de l'any anterior, el volum {'puja' if var >= 0 else 'baixa'} "
              f"un {fmt(abs(var), 1)} %.")
    else:
        p3 = "No hi ha dades del mateix període de l'any anterior per comparar."
    return Tabla("Subministrament d'aigua en alta", f"{per.capitalize()}{filtro}",
                 [nom_col, "Volum (m³)", "% del total", "Variació interanual (%)"], filas,
                 [p1 + " " + p2, p3])


def sequera(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    filas, pcts = [], []
    for periodo, vol, cabal in conn.execute("""
            SELECT periodo, sum(volumen_m3)::float, sum(caudal_medio_m3s)::float
            FROM suministro WHERE periodo BETWEEN %s AND %s GROUP BY 1 ORDER BY 1""", (ini, fin)):
        ant = conn.execute("SELECT sum(volumen_m3)::float FROM suministro WHERE periodo = %s",
                           (_menos_un_anio(periodo),)).fetchone()[0]
        pct = cabal / CONCESION_M3S * 100
        pcts.append(pct)
        filas.append([f"{MESES_CA[periodo.month - 1]} {periodo.year}", fmt(vol / 1e6, 2), fmt(cabal, 2),
                      fmt(pct, 1), fmt((vol / ant - 1) * 100, 1) if ant else "–"])
    per = nombre_periodo(ini, fin)
    mitja = sum(pcts) / len(pcts)
    p1 = (f"Durant {per} el cabal mitjà captat de l'Ebre va ser del {fmt(mitja, 1)} % de la concessió "
          f"de {fmt(CONCESION_M3S, 0)} m³/s, amb un màxim del {fmt(max(pcts), 1)} %.")
    p2 = rnd.choice([
        "El sistema no ha necessitat restriccions de subministrament als consorciats.",
        "Es recomana mantenir el seguiment de les reserves i les mesures d'estalvi als municipis amb més consum.",
    ]) if max(pcts) < 75 else ("El cabal s'acosta al límit de la concessió: cal activar el pla d'actuació "
                                "en situació de sequera i informar l'ACA.")
    return Tabla("Informe de sequera", per.capitalize(),
                 ["Mes", "Volum (hm³)", "Cabal mitjà (m³/s)", "% de la concessió", "Variació interanual (%)"],
                 filas, [p1, p2])


def qualitat(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    where, args = _filtro_sql(filtros)
    filas, total, fuera, peores = [], 0, 0, []
    for nombre, unidad, n, ok, media in conn.execute(f"""
            SELECT p.nombre, p.unidad, count(*), sum(a.cumple::int), avg(a.valor)::float
            FROM analitica a
            JOIN parametro_calidad p ON p.id = a.parametro_id
            JOIN punto_entrega pe ON pe.id = a.punto_id
            JOIN consorciado c ON c.id = pe.consorciado_id
            JOIN comarca co ON co.id = c.comarca_id
            WHERE a.fecha >= %s AND a.fecha < (%s::date + interval '1 month') {where}
            GROUP BY p.nombre, p.unidad ORDER BY p.nombre""", [ini, fin, *args]):
        total += n
        fuera += n - ok
        if n - ok:
            peores.append((n - ok, nombre))
        filas.append([nombre, unidad, n, fmt(ok / n * 100, 1), n - ok, fmt(media, 2)])
    per = nombre_periodo(ini, fin)
    filtro = _texto_filtro(conn, filtros)
    p1 = (f"{per.capitalize()} s'han fet {fmt(total)} analítiques als punts de lliurament{filtro}, "
          f"amb un compliment del RD 3/2023 del {fmt((total - fuera) / total * 100, 2)} %.")
    if peores:
        peores.sort(reverse=True)
        p2 = ("Valors fora de límit: " + ", ".join(f"{nom} ({k})" for k, nom in peores) +
              ". S'han notificat al Sinac i s'ha repetit el mostreig.")
    else:
        p2 = "No s'ha detectat cap valor fora de límit."
    return Tabla("Qualitat de l'aigua", f"{per.capitalize()}{filtro}",
                 ["Paràmetre", "Unitat", "Analítiques", "% compliment", "Fora de límit", "Valor mitjà"],
                 filas, [p1, p2])


def facturacio(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    agrupacion = agrupacion or "tipo"
    expr = {"comarca": "co.nombre", "tipo": "c.tipo::text", "consorciado": "c.nombre",
            "mes": "to_char(f.periodo, 'YYYY-MM')"}[agrupacion]
    where, args = _filtro_sql(filtros)
    filas, tm3, teur = [], 0.0, 0.0
    for g, m3, eur in conn.execute(f"""
            SELECT {expr}, sum(f.m3_facturados)::float, sum(f.importe_eur)::float
            FROM facturacion f JOIN consorciado c ON c.id = f.consorciado_id
            JOIN comarca co ON co.id = c.comarca_id
            WHERE f.periodo BETWEEN %s AND %s {where} GROUP BY 1 ORDER BY 3 DESC""", [ini, fin, *args]):
        tm3 += m3
        teur += eur
        filas.append([g, fmt(m3), fmt(eur, 2), fmt(eur / m3, 4)])
    filas.append(["Total", fmt(tm3), fmt(teur, 2), fmt(teur / tm3, 4)])
    per = nombre_periodo(ini, fin)
    filtro = _texto_filtro(conn, filtros)
    p1 = rnd.choice([
        f"La facturació de {per} als consorciats{filtro} puja a {fmt(teur, 2)} € per {fmt(tm3 / 1e6, 2)} hm³.",
        f"{per.capitalize()} s'han facturat {fmt(tm3 / 1e6, 2)} hm³{filtro}, per un import de {fmt(teur, 2)} €.",
    ])
    p2 = f"La tarifa mitjana aplicada és de {fmt(teur / tm3, 4)} €/m³."
    return Tabla("Facturació", f"{per.capitalize()}{filtro}",
                 [agrupacion.capitalize().replace("Tipo", "Tipus"), "m³ facturats", "Import (€)", "€/m³"],
                 filas, [p1 + " " + p2])


def energia(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    vol = conn.execute("SELECT sum(volumen_m3)::float FROM suministro WHERE periodo BETWEEN %s AND %s",
                       (ini, fin)).fetchone()[0]
    filas, total = [], 0.0
    for nombre, tipo, kwh in conn.execute("""
            SELECT i.nombre, i.tipo::text, sum(e.kwh)::float FROM consumo_energia e
            JOIN instalacion i ON i.id = e.instalacion_id
            WHERE e.periodo BETWEEN %s AND %s GROUP BY 1, 2 ORDER BY 3 DESC""", (ini, fin)):
        total += kwh
        filas.append([nombre, tipo, fmt(kwh), fmt(kwh / vol, 3)])
    filas.append(["Total", "", fmt(total), fmt(total / vol, 3)])
    per = nombre_periodo(ini, fin)
    p1 = (f"{per.capitalize()} les instal·lacions del CAT han consumit {fmt(total / 1e6, 2)} GWh, "
          f"{fmt(total / vol, 3)} kWh per m³ subministrat.")
    p2 = f"{filas[0][0]} és la instal·lació amb més consum ({filas[0][2]} kWh)."
    return Tabla("Consum d'energia", per.capitalize(), ["Instal·lació", "Tipus", "kWh", "kWh/m³"],
                 filas, [p1 + " " + p2])


def inversions(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    where, args = ("", [])
    if filtros.get("comarcas"):
        where, args = " WHERE co.codigo = ANY(%s)", [filtros["comarcas"]]
    filas, tp, te = [], 0.0, 0.0
    for nombre, com, pres, eje, av in conn.execute(f"""
            SELECT p.nombre, co.nombre, p.presupuesto_eur::float, p.ejecutado_eur::float, p.avance_pct::float
            FROM proyecto_inversion p JOIN comarca co ON co.id = p.comarca_id{where}
            ORDER BY p.presupuesto_eur DESC""", args):
        tp += pres
        te += eje
        filas.append([nombre, com, fmt(pres, 2), fmt(eje, 2), fmt(av, 1)])
    per = nombre_periodo(ini, fin)
    filtro = _texto_filtro(conn, filtros)
    p1 = (f"Seguiment de la cartera d'inversions a {per}{filtro}: {len(filas)} projectes amb un pressupost "
          f"de {fmt(tp, 2)} € i {fmt(te, 2)} € executats ({fmt(te / tp * 100, 1)} %).")
    p2 = f"El projecte més gran és «{filas[0][0]}», amb un avanç del {filas[0][4]} %."
    return Tabla("Inversions", f"{per.capitalize()}{filtro}",
                 ["Projecte", "Comarca", "Pressupost (€)", "Executat (€)", "Avanç (%)"], filas, [p1, p2])


def memoria(conn, ini, fin, filtros, agrupacion, rnd) -> Tabla:
    q = lambda sql, *a: conn.execute(sql, a).fetchone()[0]  # noqa: E731
    vol = q("SELECT sum(volumen_m3)::float FROM suministro WHERE periodo BETWEEN %s AND %s", ini, fin)
    mun = q("""SELECT sum(s.volumen_m3)::float FROM suministro s JOIN punto_entrega pe ON pe.id = s.punto_id
               JOIN consorciado c ON c.id = pe.consorciado_id
               WHERE c.tipo = 'municipio' AND s.periodo BETWEEN %s AND %s""", ini, fin)
    eur = q("SELECT sum(importe_eur)::float FROM facturacion WHERE periodo BETWEEN %s AND %s", ini, fin)
    kwh = q("SELECT sum(kwh)::float FROM consumo_energia WHERE periodo BETWEEN %s AND %s", ini, fin)
    ok = q("""SELECT avg(cumple::int)::float * 100 FROM analitica
              WHERE fecha >= %s AND fecha < (%s::date + interval '1 month')""", ini, fin)
    eje = q("SELECT sum(ejecutado_eur)::float FROM proyecto_inversion")
    n_mun = q("SELECT count(*) FROM consorciado WHERE tipo = 'municipio'")
    n_ind = q("SELECT count(*) FROM consorciado WHERE tipo = 'industria'")
    filas = [["Volum subministrat (hm³)", fmt(vol / 1e6, 2)],
             ["Consum municipal (%)", fmt(mun / vol * 100, 1)],
             ["Consum industrial (%)", fmt(100 - mun / vol * 100, 1)],
             ["Consorciats (municipis / indústries)", f"{n_mun} / {n_ind}"],
             ["Facturació (€)", fmt(eur, 2)],
             ["Energia (kWh/m³)", fmt(kwh / vol, 3)],
             ["Compliment de qualitat (%)", fmt(ok, 2)],
             ["Inversió executada acumulada (€)", fmt(eje, 2)]]
    per = nombre_periodo(ini, fin)
    return Tabla("Memòria anual", per.capitalize(), ["Indicador", "Valor"], filas, [
        f"Durant {per} el Consorci d'Aigües de Tarragona ha subministrat {fmt(vol / 1e6, 2)} hm³ a "
        f"{n_mun} municipis i {n_ind} indústries; el {fmt(mun / vol * 100, 1)} % del volum ha anat als municipis.",
        f"La facturació ha estat de {fmt(eur, 2)} €, el consum energètic de {fmt(kwh / vol, 3)} kWh/m³ i el "
        f"compliment de qualitat del {fmt(ok, 2)} %.",
        "La Memòria es presenta a l'Assemblea General i recull l'activitat de tots els departaments del consorci.",
    ])


CALCULO = {"SUBM": subministrament, "SEQ": sequera, "QUAL": qualitat, "FACT": facturacio,
           "ENER": energia, "INV": inversions, "MEM": memoria}


def calcular(conn: psycopg.Connection, plantilla: str, ini: date, fin: date,
             filtros: dict | None = None, agrupacion: str | None = None,
             rnd: random.Random | None = None) -> Tabla:
    return CALCULO[plantilla](conn, ini, fin, filtros or {}, agrupacion, rnd or random.Random(0))
