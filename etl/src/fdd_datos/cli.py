"""Línea de órdenes: `uv run fdd-datos --help`."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date

from . import config, db, muestras, sinteticos, vector


def _emb(args):
    return vector.Hashing() if getattr(args, "sin_modelo", False) else vector.Ollama(args.modelo)


def cmd_db_reset(args):
    db.reiniciar()
    print("Esquema y catálogos recreados.")


def cmd_datos(args):
    with db.transaccion() as conn:
        r = sinteticos.generar(conn, date.fromisoformat(args.hasta), args.meses, args.semilla)
    print(f"{r.consorciados} consorciados ({r.municipios} municipios, {r.industrias} industrias), "
          f"{r.puntos} puntos, {r.suministro} registros de suministro, {r.analiticas} analíticas.")
    for anio, hm3 in sorted(r.hm3_por_anio.items()):
        print(f"  {anio}: {hm3:.1f} hm³")


def cmd_muestras(args):
    with db.transaccion() as conn:
        ms = muestras.generar(conn, semilla=args.semilla)
    print(f"{len(ms)} exportaciones en {config.DIR_VAR / 'carpetas'}")


def cmd_perfiles(args):
    with db.transaccion() as conn:
        print(json.dumps(vector.actualizar_perfiles(conn, _emb(args)), ensure_ascii=False))


def _mostrar(p: vector.Propuesta):
    dep = p.departamento or "revísala"
    print(f"archivo {p.archivo_id}: {dep:9} (similitud {p.puntuacion:.3f}, margen {p.margen:.3f})")


def cmd_exportacion(args):
    with db.transaccion() as conn:
        _mostrar(vector.procesar_exportacion(conn, args.archivo_id, _emb(args)))


def cmd_todo(args):
    emb = _emb(args)
    with db.transaccion() as conn:
        ids = [r[0] for r in conn.execute("""
            SELECT e.archivo_id FROM exportacion e WHERE NOT EXISTS (
              SELECT 1 FROM propuesta_destino p WHERE p.archivo_id = e.archivo_id AND p.estado <> 'propuesto')
            ORDER BY 1""")]
        for aid in ids:
            _mostrar(vector.procesar_exportacion(conn, aid, emb))


def cmd_evaluar(args):
    with db.transaccion() as conn:
        verdad = muestras.etiquetas(conn) if args.contra_plantilla else None
        r = vector.evaluar(conn, _emb(args), verdad=verdad)
    print(json.dumps(r, ensure_ascii=False, indent=2))


def cmd_buscar(args):
    with db.transaccion() as conn:
        for aid, texto, sim in vector.buscar(conn, args.pregunta, args.k, _emb(args), args.departamento):
            print(f"[{sim:.3f}] archivo {aid}: {texto[:160]}")


def cmd_demo(args):
    """Todo de cero: esquema, datos, muestras, enrutado en frío, confirmaciones y evaluación."""
    emb = _emb(args)
    t0 = time.time()
    db.reiniciar()
    with db.transaccion() as conn:
        sinteticos.generar(conn)
        ms = muestras.generar(conn, semilla=args.semilla)
    print(f"1. {len(ms)} exportaciones de muestra generadas")

    with db.transaccion() as conn:
        vector.actualizar_perfiles(conn, emb)
        props = [vector.procesar_exportacion(conn, m.archivo_id, emb) for m in ms]
    aciertos = sum(p.departamento == m.departamento for p, m in zip(props, ms))
    revisar = sum(p.departamento is None for p in props)
    print(f"2. Arranque en frío (solo descripciones): {aciertos}/{len(ms)} aciertos, {revisar} «revísala»")

    # Los usuarios deciden: el autor confirma o corrige con el departamento correcto
    for p, m in zip(props, ms):
        with db.transaccion(usuario_id=m.autor_id) as conn:
            vector.decidir(conn, p.id, m.autor_id, m.departamento)
    with db.transaccion() as conn:
        n = vector.actualizar_perfiles(conn, emb)
        print(f"3. Perfiles recalculados con lo confirmado: {n}")
        r = vector.evaluar(conn, emb)
    print(f"4. Validación dejando uno fuera: acierto {r['acierto_global']:.1%} "
          f"({r['revisala']} «revísala» de {r['exportaciones']})")
    print(json.dumps(r["confusion"], ensure_ascii=False))
    print(f"   {time.time() - t0:.0f} s con {emb.modelo}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fdd-datos", description="Datos y vectorización del CAT")
    ap.add_argument("--modelo", default=config.EMBED_MODELO, help="modelo de embeddings de Ollama")
    ap.add_argument("--sin-modelo", action="store_true",
                    help="embeddings de prueba sin Ollama (no sirven para producción)")
    sub = ap.add_subparsers(required=True)

    g = sub.add_parser("db", help="esquema").add_subparsers(required=True)
    g.add_parser("reset", help="borra y recrea el esquema y los catálogos").set_defaults(f=cmd_db_reset)

    p = sub.add_parser("datos", help="datos sintéticos del CAT").add_subparsers(required=True)
    q = p.add_parser("generar")
    q.add_argument("--hasta", default="2026-10-01", help="último mes (AAAA-MM-01)")
    q.add_argument("--meses", type=int, default=24)
    q.add_argument("--semilla", type=int, default=2026)
    q.set_defaults(f=cmd_datos)

    p = sub.add_parser("muestras", help="exportaciones de muestra").add_subparsers(required=True)
    q = p.add_parser("generar")
    q.add_argument("--semilla", type=int, default=2026)
    q.set_defaults(f=cmd_muestras)

    v = sub.add_parser("vector", help="vectorización y enrutado").add_subparsers(required=True)
    v.add_parser("perfiles", help="recalcula los perfiles de departamento").set_defaults(f=cmd_perfiles)
    q = v.add_parser("exportacion", help="vectoriza una exportación y propone destino")
    q.add_argument("archivo_id", type=int)
    q.set_defaults(f=cmd_exportacion)
    v.add_parser("todo", help="procesa todas las exportaciones sin decidir").set_defaults(f=cmd_todo)
    q = v.add_parser("evaluar", help="validación dejando uno fuera")
    q.add_argument("--contra-plantilla", action="store_true",
                   help="compara con el departamento de la plantilla y no con el confirmado")
    q.set_defaults(f=cmd_evaluar)
    q = v.add_parser("buscar", help="fragmentos más parecidos a una pregunta")
    q.add_argument("pregunta")
    q.add_argument("-k", type=int, default=5)
    q.add_argument("--departamento")
    q.set_defaults(f=cmd_buscar)

    q = sub.add_parser("demo", help="todo de cero, de punta a punta")
    q.add_argument("--semilla", type=int, default=2026)
    q.set_defaults(f=cmd_demo)

    args = ap.parse_args(argv)
    try:
        args.f(args)
    except Exception as e:  # mensaje claro en vez de traza para errores esperables
        if isinstance(e, (LookupError, ValueError)) or str(e).startswith("FDD:"):
            sys.exit(f"Error: {e}")
        raise


if __name__ == "__main__":
    main()
