# Supabase · Cambiar la v11 por la del paquete del ETL

Para: Héctor (BD). Con: Bouba (backend) e Izan (ETL). 01/12/2026.
Rama: `izan/integracion-supabase` (front/back de Richard + `hector/supabase-migraciones` + `bouba/integracion-etl`).

## Qué se ha decidido

La v11 buena es la de Bouba: las tablas de vectorización iguales a las del ETL v1.1
(`propuesto/confirmado/corregido`, trozos `resumen/tabla/texto`, «revísala» por margen 0,02).
El backend llama directamente al paquete `fdd_datos` y vectoriza solo, después de exportar.

De tu revisión se mantienen los dos cambios:

- pgvector en `public` (si se activó desde el panel, la migración lo mueve).
- `fragmento.archivo_id` apunta a `archivo(id)`, para el OCR. `propuesta_destino` sigue colgando
  de una exportación.

## Qué hay que hacer en Supabase

Si ya aplicaste tu v11, `supabase db push` no la vuelve a aplicar (la versión
`20261127100300` ya consta como hecha). Hay que quitarla a mano. Las tablas están vacías, así
que no se pierde nada.

**1. Ver qué v11 hay:**

```sql
select enum_range(null::cat.estado_propuesta);
-- {pendiente,confirmado,cambiado} → la tuya: sigue con el paso 2
-- {propuesto,confirmado,corregido} → ya está la buena: salta al paso 3
```

**2. Quitar tu v11** (SQL Editor). Si hay datos en las tablas, se para sin borrar nada:

```sql
do $$
begin
  if (select count(*) from cat.fragmento) + (select count(*) from cat.propuesta_destino) > 0 then
    raise exception 'Hay datos en fragmento o propuesta_destino: no se borra nada';
  end if;
end $$;
drop table cat.propuesta_destino, cat.departamento_perfil, cat.fragmento cascade;
drop type cat.estado_propuesta, cat.tipo_fragmento;
delete from supabase_migrations.schema_migrations where version = '20261127100300';
```

**3. Aplicar** desde `backend/` en la rama `izan/integracion-supabase`:

```bash
supabase db push    # aplica la v11 nueva y 20261130100000_retornado_sale_del_lote
```

**4. Comprobar:**

```sql
select enum_range(null::cat.estado_propuesta);                             -- {propuesto,confirmado,corregido}
select confrelid::regclass from pg_constraint
  where conrelid = 'cat.fragmento'::regclass and contype = 'f';            -- cat.archivo
select extnamespace::regnamespace from pg_extension where extname = 'vector';  -- public
select tgname from pg_trigger where tgrelid = 'cat.propuesta_destino'::regclass
  and not tgisinternal;                                                    -- trg_propuesta_decision
```

Probado en local el 01/12: tu v11 → paso 2 → v11 nueva y la migración de retornados, sin errores.

## Pendiente de ti

- `20261130100000_retornado_sale_del_lote_pendiente_hector.sql` (de Bouba): un archivo retornado
  se puede revisar en un lote nuevo. Revísala y quítale el `_pendiente_hector`.

## Para el servidor del backend (Bouba)

Además de `DATABASE_URL` (Session pooler), `SUPABASE_URL` y la `service_role`:

```
OLLAMA_URL=http://localhost:11434
MODELO_EMBEDDING=bge-m3
EMBEDDINGS=ollama
MARGEN_MINIMO=0.02
```

Con `OLLAMA_URL` vacío no hay vectores ni departamento propuesto. Si se usa `EMBEDDINGS=hashing`
(el de los tests), los vectores no sirven para la demo.
