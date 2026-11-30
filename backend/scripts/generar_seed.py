"""Genera supabase/seed.sql con datos SINTÉTICOS (regla 8).

Uso: python scripts/generar_seed.py
Siempre sale lo mismo (semilla fija), así los tests pueden contar con las cifras.
"""
import random
from datetime import date
from pathlib import Path

random.seed(2026)

USUARIOS = [
    # id, login, nombre, departamento, roles
    ("00000000-0000-4000-8000-000000000001", "nvalls", "Núria Valls", "explotacio", ["redactor"]),
    ("00000000-0000-4000-8000-000000000002", "cmas", "Carles Mas", "direccio", ["revisor"]),
    ("00000000-0000-4000-8000-000000000003", "lsoler", "Laia Soler", "sistemes", ["admin"]),
    ("00000000-0000-4000-8000-000000000004", "jpuig", "Jordi Puig", "qualitat", ["redactor", "revisor"]),
    ("00000000-0000-4000-8000-000000000005", "aroig", "Anna Roig", "economic", ["redactor"]),
]

CONSORCIADOS = [
    # nombre, comarca, tipo, poblacion, puntos
    ("Tarragona", "tarragones", "municipio", 136000, 3),
    ("Reus", "baix-camp", "municipio", 107000, 2),
    ("Cambrils", "baix-camp", "municipio", 35000, 1),
    ("Valls", "alt-camp", "municipio", 25000, 1),
    ("El Vendrell", "baix-penedes", "municipio", 38000, 1),
    ("Montblanc", "conca-barbera", "municipio", 7500, 1),
    ("Falset", "priorat", "municipio", 2900, 1),
    ("L'Ametlla de Mar", "baix-ebre", "municipio", 7600, 1),
    ("Salou", "tarragones", "municipio", 28000, 1),
    ("Polígon Químic Sud", "tarragones", "industria", None, 2),
    ("Polígon Químic Nord", "tarragones", "industria", None, 1),
    ("Indústries del Baix Camp", "baix-camp", "industria", None, 1),
]

DESTINATARIOS = [
    ("Direcció del CAT", "direccion", "direccio@cat.example"),
    ("Junta General", "junta", "junta@cat.example"),
    ("Assemblea", "asamblea", "assemblea@cat.example"),
    ("Agència de Salut Pública", "sanidad", "salut@cat.example"),
    ("Agència Catalana de l'Aigua", "aca", "aca@cat.example"),
    ("Consorciats", "consorciado", "consorciats@cat.example"),
]
PLANTILLA_DEST = {"subministrament": ["direccion", "consorciado"], "sequera": ["direccion", "aca", "junta"]}


def q(s):
    return "null" if s is None else "'" + str(s).replace("'", "''") + "'"


def meses(desde, hasta):
    y, m = desde
    while (y, m) <= hasta:
        yield date(y, m, 1)
        m += 1
        if m == 13:
            y, m = y + 1, 1


def main():
    out = ["-- Datos SINTÉTICOS de Font de Dades (generado por scripts/generar_seed.py). No son datos reales del CAT.",
           "set search_path = cat, public;", ""]

    out.append("-- Usuarios de demo: se crean en auth.users y el trigger B3 crea cat.usuario")
    for uid, login, nombre, dep, _ in USUARIOS:
        out.append(
            "insert into auth.users (id, email, raw_user_meta_data) values "
            f"({q(uid)}, {q(login + '@cat.example')}, {q('{\"nombre\": \"' + nombre + '\", \"departamento\": \"' + dep + '\"}')}::jsonb);"
        )
    for uid, *_, roles in USUARIOS:
        for r in roles:
            out.append(f"insert into usuario_rol (usuario_id, rol) values ({q(uid)}, {q(r)});")
    out.append("update usuario set ruta_archivador = '/arxiu/' || split_part(email::text, '@', 1);")
    out.append("")

    for nombre, tipo, email in DESTINATARIOS:
        out.append(f"insert into destinatario (nombre, tipo, email) values ({q(nombre)}, {q(tipo)}, {q(email)});")
    for plantilla, tipos in PLANTILLA_DEST.items():
        for t in tipos:
            out.append(
                "insert into plantilla_destinatario (plantilla_id, destinatario_id) "
                f"select p.id, d.id from plantilla_informe p, destinatario d where p.codigo = {q(plantilla)} and d.tipo = {q(t)};"
            )
    out.append("")

    filas_sum = []
    for nombre, comarca, tipo, pob, npuntos in CONSORCIADOS:
        out.append(
            "insert into consorciado (comarca_id, nombre, tipo, poblacion) "
            f"select id, {q(nombre)}, {q(tipo)}, {pob if pob else 'null'} from comarca where codigo = {q(comarca)};"
        )
        base = (pob or 60000) * 4.5  # m3/mes del consorciado, aproximado
        for i in range(1, npuntos + 1):
            punto = f"{nombre} · P{i}"
            out.append(
                "insert into punto_entrega (consorciado_id, nombre, deposito) "
                f"select id, {q(punto)}, {q('Dipòsit ' + str(i))} from consorciado where nombre = {q(nombre)};"
            )
            for p in meses((2025, 1), (2026, 10)):
                estacional = 1 + 0.25 * (1 if p.month in (6, 7, 8) else 0) - 0.1 * (1 if p.month in (12, 1, 2) else 0)
                vol = round(base / npuntos * estacional * random.uniform(0.9, 1.1), 2)
                filas_sum.append(f"(({'select id from punto_entrega where nombre = ' + q(punto)}), {q(p.isoformat())}, {vol})")
    out.append("")
    out.append("insert into suministro (punto_id, periodo, volumen_m3) values")
    out.append(",\n".join(filas_sum) + ";")

    Path(__file__).resolve().parent.parent.joinpath("supabase", "seed.sql").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("supabase/seed.sql:", len(filas_sum), "filas de suministro")


if __name__ == "__main__":
    main()
