"""R2 · Esquema de la base (migraciones de Héctor + Bouba + Izan).

El 09/12/2026 la rama front/back tenía 11 tests rotos porque la migración v11 traía otros valores
de enumerado (`pendiente/cambiado`, `cuerpo/titulo`) que los que usan el backend y el paquete del
ETL (`propuesto/corregido`, `texto`). El snapshot de enumerados lo habría cazado el mismo día,
y R4 comprueba además que exportar no deja avisos de vectorización (fallaba en silencio).
"""
from snapshots import comprobar


def _enums(sql) -> dict[str, list[str]]:
    filas = sql("""select t.typname, e.enumlabel from pg_type t join pg_enum e on e.enumtypid = t.oid
                   join pg_namespace n on n.oid = t.typnamespace where n.nspname = 'cat'
                   order by t.typname, e.enumsortorder""")
    out: dict[str, list[str]] = {}
    for tipo, valor in filas:
        out.setdefault(tipo, []).append(valor)
    return out


def test_enumerados(sql):
    comprobar("r2_enums", _enums(sql))


def test_tablas_y_columnas(sql):
    filas = sql("""select table_name, column_name, data_type, is_nullable from information_schema.columns
                   where table_schema = 'cat' order by table_name, ordinal_position""")
    out: dict[str, list[str]] = {}
    for tabla, col, tipo, nulo in filas:
        out.setdefault(tabla, []).append(f"{col} {tipo}{'' if nulo == 'YES' else ' not null'}")
    comprobar("r2_tablas", out)


def test_triggers_y_rls(sql):
    triggers = sql("""select event_object_table || '.' || trigger_name || ' ' || action_timing || ' ' || event_manipulation
                      from information_schema.triggers where trigger_schema = 'cat' order by 1""")
    rls = sql("""select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace
                 where n.nspname = 'cat' and c.relkind = 'r' and c.relrowsecurity order by 1""")
    politicas = sql("select tablename || '.' || policyname || ' ' || cmd from pg_policies where schemaname = 'cat' order by 1")
    comprobar("r2_triggers_rls", {"triggers": [t[0] for t in triggers], "rls": [r[0] for r in rls],
                                  "politicas": [p[0] for p in politicas]})


def test_seed_estable(sql):
    """Los datos sintéticos de los que salen las cifras de referencia (R3)."""
    cuentas = {}
    for tabla in ("usuario", "usuario_rol", "departamento", "plantilla_informe", "destinatario", "comarca",
                  "consorciado", "punto_entrega", "suministro"):
        cuentas[tabla] = sql(f"select count(*) from cat.{tabla}")[0][0]
    cuentas["suministro_m3_total"] = float(sql("select round(sum(volumen_m3), 2) from cat.suministro")[0][0])
    cuentas["suministro_meses"] = [str(m[0]) for m in sql("select distinct periodo from cat.suministro order by 1")]
    comprobar("r2_seed", cuentas)
