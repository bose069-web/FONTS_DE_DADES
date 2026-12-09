"""Curva de aprendizaje del enrutado: cuánto acierta con k exportaciones confirmadas por departamento.

Uso, contra la base LOCAL del ETL (nunca Supabase), después de `fdd-datos demo`:

    FDD_DATABASE_URL=postgresql://fdd:fdd@localhost:5433/fdd uv run python scripts/curva_enrutado.py

Para cada k se repiten 30 sorteos: se eligen k exportaciones confirmadas de cada departamento como
«ya decididas», se calculan los perfiles (descripción + esas k) y se propone departamento para el
resto. La variante «con Obres» añade el departamento que en Supabase existe pero no tiene muestras.

Para comparar modelos de embeddings: FDD_EMBED_MODELO=<modelo> (rehaciendo antes la demo con él).
"""
import random

import numpy as np
import psycopg

from fdd_datos import config, vector as V

N_SORTEOS = 30
KS = [0, 1, 2, 3, 5]


def cargar(conn):
    filas = conn.execute("""
        SELECT pd.archivo_id, d.codigo, avg(f.embedding)::text
        FROM propuesta_destino pd JOIN departamento d ON d.id = pd.departamento_final_id
        JOIN fragmento f ON f.archivo_id = pd.archivo_id
        WHERE pd.estado <> 'propuesto' GROUP BY 1, 2 ORDER BY 1""").fetchall()
    codigos = [r[0] for r in conn.execute("SELECT codigo FROM departamento ORDER BY id")]
    por_dep: dict[str, list] = {}
    for _, cod, v in filas:
        por_dep.setdefault(cod, []).append((cod, V._normaliza(V._arr(v))))
    return codigos, por_dep


def medir(desc, por_dep, k, rnd):
    entreno, prueba = [], []
    for ds in por_dep.values():
        ds = ds[:]
        rnd.shuffle(ds)
        entreno += ds[:k]
        prueba += ds[k:]
    sumas = {c: desc[c].copy() for c in desc}
    for cod, v in entreno:
        sumas[cod] += v
    perfiles = {c: V._normaliza(s) for c, s in sumas.items()}
    ok = rev = mal = 0
    errores: dict[str, int] = {}
    for cod, v in prueba:
        (top, s1), (_, s2) = list(V.puntuar(v, perfiles).items())[:2]
        if s1 - s2 < config.MARGEN_MINIMO:
            rev += 1
        elif top == cod:
            ok += 1
        else:
            mal += 1
            errores[f"{cod}→{top}"] = errores.get(f"{cod}→{top}", 0) + 1
    n = len(prueba)
    return ok / n, rev / n, mal / n, errores


def main():
    emb = V.Ollama()
    with psycopg.connect(config.DATABASE_URL) as conn:
        codigos, por_dep = cargar(conn)
    print(f"Modelo {emb.modelo} · muestras por departamento:",
          {c: len(v) for c, v in sorted(por_dep.items())})
    desc = dict(zip(codigos, emb.embed([V.DESCRIPCION.get(c, c) for c in codigos])))
    variantes = {"sin Obres": desc}
    if "OBR" not in desc:
        variantes["con Obres"] = dict(desc, OBR=emb.embed([V.DESCRIPCION["OBR"]])[0])
    for nombre, d in variantes.items():
        print(nombre)
        for k in KS:
            rnd = random.Random(42)
            vals = [medir(d, por_dep, k, rnd) for _ in range(N_SORTEOS if k else 1)]
            ok, rev, mal = (float(np.mean([v[i] for v in vals])) for i in range(3))
            err: dict[str, int] = {}
            for v in vals:
                for e, n in v[3].items():
                    err[e] = err.get(e, 0) + n
            peores = sorted(err.items(), key=lambda x: -x[1])[:3]
            print(f"  k={k}: acierto {ok:6.1%} · revísala {rev:6.1%} · propone mal {mal:5.1%}  {peores}")


if __name__ == "__main__":
    main()
