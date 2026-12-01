# Base de datos (E-R v1.1)

PostgreSQL 17 con pgvector. El esquema sigue el E-R v1.1 (aplicación + datos del CAT +
vectorización y enrutado).

```bash
docker compose up -d        # crea fdd y fdd_test en localhost:5433 (usuario/contraseña fdd)
```

La primera vez que arranca el contenedor se ejecutan, en orden, `schema/*.sql` y
`seed/*.sql`. Para empezar de cero: `docker compose down -v && docker compose up -d`, o
`uv run fdd-datos db reset` desde `etl/`.

| Fichero | Contenido |
|---|---|
| `schema/001_extensiones_y_tipos.sql` | citext, vector y los tipos enumerados |
| `schema/010_app.sql` | usuarios, carpetas, archivos, informes, versiones, cambios, exportaciones, lotes, envíos, mensajes |
| `schema/020_datos_cat.sql` | consorciados, puntos de entrega, suministro, facturación, energía, calidad, inversiones |
| `schema/030_vectorizacion.sql` | fragmento, departamento_perfil, propuesta_destino |
| `schema/040_reglas.sql` | triggers de reglas de negocio y auditoría |
| `schema/050_indices.sql` | índices de claves foráneas y HNSW de los embeddings |
| `seed/010_catalogos.sql` | departamentos, comarcas, plantillas, destinatarios, parámetros RD 3/2023, instalaciones |
| `seed/020_usuarios_demo.sql` | 9 usuarios de demo con UUID fijos |

## Reglas que garantiza la base

- Nadie revisa su propio lote; el redactor necesita rol de redactor y el revisor, de revisor.
- Retornar un archivo exige comentario; solo decide el revisor del lote.
- Un archivo no puede estar en dos lotes abiertos a la vez.
- Solo se envía lo aprobado, y un archivo enviado ya no cambia de decisión.
- No se envía dos veces el mismo archivo al mismo destinatario (salvo si el envío falló).
- Un destinatario con envíos no se puede borrar.
- Un solo cambio pendiente por informe; un cambio confirmado apunta a una versión nueva del mismo informe.
- `analitica.cumple` y `facturacion.importe_eur` los calcula la base, no la aplicación.
- Una propuesta de destino decidida no se reabre; al decidirla se clasifica el archivo.

Los errores de los triggers empiezan por `FDD:` y usan los códigos de PostgreSQL
(`check_violation`, `unique_violation`), así que el backend puede tratarlos como cualquier
restricción.

## Auditoría

Lotes, decisiones, envíos, cambios y propuestas de destino quedan en `auditoria`. Para que
conste quién actúa, el backend debe ejecutar en cada transacción:

```sql
SELECT set_config('fdd.usuario_id', '<uuid del usuario>', true);
```

Sin eso, la acción queda como del sistema (`actor_id` nulo).
