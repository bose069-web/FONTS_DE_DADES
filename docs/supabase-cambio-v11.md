# Supabase · Estado de la base y qué revisar

Para: Héctor (BD). Con: Bouba (backend) e Izan (ETL). 01/12/2026.
Rama: `izan/integracion-supabase` (front/back de Richard + `hector/supabase-migraciones` + `bouba/integracion-etl`).

## Qué se ha decidido

La v11 buena es la de Bouba: las tablas de vectorización iguales a las del ETL v1.1
(`propuesto/confirmado/corregido`, trozos `resumen/tabla/texto`, «revísala» por margen 0,02).
El backend llama directamente al paquete `fdd_datos` y vectoriza solo, después de exportar.

De tu revisión se mantienen los dos cambios:

- pgvector en `public`.
- `fragmento.archivo_id` apunta a `archivo(id)`, para el OCR. `propuesta_destino` sigue colgando
  de una exportación.

## Cómo está Supabase (comprobado por Izan el 01/12)

Ya tiene la v11 buena: no hay que borrar ni rehacer nada.

| Qué | Estado |
|---|---|
| `cat.estado_propuesta` / `cat.tipo_fragmento` | `{propuesto,confirmado,corregido}` / `{resumen,tabla,texto}` |
| FK de `fragmento` | `cat.archivo` |
| pgvector | `public`, 0.8.2, `vector(1024)` |
| Trigger de `propuesta_destino` | `trg_propuesta_decision` |
| Columnas de `propuestas_api` | `version_informe.parametros`, `lote_revision.mensaje`, `envio.codigo` |
| Tablas de `cat` | 33, todas de `postgres`; RLS en todas menos los catálogos (`departamento`, `plantilla_informe`, `plantilla_destinatario`, `comarca`) |
| Usuarios | 5 en Auth con contraseña y sus roles en `cat.usuario_rol` |
| Seed | 7 departamentos, 7 plantillas, 352 suministros |

## Cambio que ha hecho Izan: revísalo

El 01/12 Izan aplicó en Supabase `20261130100000_retornado_sale_del_lote_pendiente_hector.sql`
(de Bouba). Solo cambia la función `cat.validar_archivo_en_lote()` (trigger `trg_incluye_unico` de
`incluye`): un archivo **retornado** ya no cuenta como «en otro lote activo», así que se puede
revisar en un lote nuevo. El lote original lo sigue mostrando como «Retornat».

La única diferencia con tu versión es esta línea en el `where`:

```sql
      and i.decision <> 'retornado'
```

- **Si estás de acuerdo:** quítale el `_pendiente_hector` al nombre del fichero.
- **Si no:** vuelve a tu versión en el SQL Editor (la misma función sin esa línea) y díselo a Bouba,
  porque el backend cuenta con este comportamiento.

## Cuidado: no uséis `supabase db push`

La base se montó desde el SQL Editor y no existe `supabase_migrations.schema_migrations`. Con
`db push` la CLI cree que no hay nada aplicado e intenta aplicar todas las migraciones desde la
primera, y falla porque ya existen las tablas.

Las migraciones nuevas, en el SQL Editor, fichero a fichero. Si más adelante queréis usar la CLI,
primero hay que marcar las que ya están aplicadas:

```bash
supabase migration repair --status applied 20261126000000 20261127100000 20261127100100 \
  20261127100200 20261127100300 20261130100000
```

## Para el servidor del backend (Bouba)

Además de `DATABASE_URL` (Session pooler: usuario `postgres.REF`, puerto 5432), `SUPABASE_URL` y la
`service_role`:

```
OLLAMA_URL=http://localhost:11434
MODELO_EMBEDDING=bge-m3
EMBEDDINGS=ollama
MARGEN_MINIMO=0.02
```

Con `OLLAMA_URL` vacío no hay vectores ni departamento propuesto. Si se usa `EMBEDDINGS=hashing`
(el de los tests), los vectores no sirven para la demo.
