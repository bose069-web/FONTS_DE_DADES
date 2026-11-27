# fdd-datos: datos sintéticos, exportaciones y vectorización

Paquete Python (3.12, [uv](https://docs.astral.sh/uv/)) que:

1. **Genera datos sintéticos del CAT** con las proporciones del dossier: 70 municipios y
   27 industrias, ~77 hm³/año, 67 % municipal y 33 % industrial, picos de verano en la costa,
   facturación = m³ × tarifa, energía, ~23.000 analíticas y 12 proyectos de inversión.
   Nada es real salvo los nombres de los municipios.
2. **Calcula los informes de cada plantilla** (Subministrament, Sequera, Qualitat, Facturació,
   Energia, Inversions, Memòria) y los **exporta a PDF, Excel y Word**. Las cifras salen de SQL;
   el resumen solo usa esas cifras.
3. **Vectoriza cada exportación y propone el departamento destino** (encargo de Andrés).

## Puesta en marcha

```bash
docker compose up -d                  # desde la raíz del repo
ollama pull bge-m3                    # modelo de embeddings local (licencia MIT)
cd etl && uv sync
uv run fdd-datos demo                 # todo de cero, de punta a punta (~10 s)
```

## Vectorización y enrutado

```
exportar (F8) ──► extraer texto ──► fragmentos ──► bge-m3 (Ollama, local) ──► fragmento.embedding
                                                                       │
                       perfil de cada departamento ◄── confirmaciones ─┤
                                                                       ▼
                                          propuesta_destino (departamento o «revísala»)
```

- **Fragmentos**: el resumen y las filas de la tabla (de 5 en 5), cada uno con el título del
  informe delante. Máximo 60 por documento.
- **Perfil de departamento**: la descripción del departamento (arranque en frío) más la media
  de los documentos que se le han confirmado. Se recalcula con `vector perfiles`.
- **Propuesta**: el departamento cuyo perfil se parece más al documento. Si la diferencia con
  el segundo es menor que `FDD_MARGEN_MINIMO` (0,02), la propuesta queda **sin departamento**
  y la aplicación muestra «revísala». En `detalle` quedan las puntuaciones de todos.
- **Decisión**: el usuario confirma o corrige; el trigger clasifica el archivo y lo audita.

### Qué tiene que llamar el backend

```python
from fdd_datos import db, vector

with db.transaccion(usuario_id=uid) as conn:          # después de crear archivo + exportacion
    p = vector.procesar_exportacion(conn, archivo_id)  # p.departamento: "EXP" … o None

with db.transaccion(usuario_id=uid) as conn:          # cuando el usuario elige
    vector.decidir(conn, p.id, uid, "QUA")             # "confirmado" o "corregido"
```

Para el modelo de texto (RAG): `vector.buscar(conn, pregunta, k=5, departamento="QUA")`
devuelve los fragmentos más parecidos usando el índice HNSW.

### Resultados con las 52 exportaciones de muestra (bge-m3)

| Fase | Aciertos | «Revísala» | Errores |
|---|---|---|---|
| Arranque en frío (solo descripciones) | 43 / 52 | 9 | 0 |
| Con confirmaciones (validación dejando uno fuera) | 52 / 52 | 0 | 0 |

El margen mínimo es lo que evita errores en frío: en los 9 casos dudosos (Inversions y
Memòria) el primer departamento no era el correcto y quedaron para revisar. Ojo: los
documentos sintéticos son muy regulares; con exportaciones reales el acierto será menor y
habrá que revisar el margen.

## Órdenes

| Orden | Qué hace |
|---|---|
| `fdd-datos db reset` | borra y recrea el esquema y los catálogos |
| `fdd-datos datos generar [--hasta 2026-10-01 --meses 24 --semilla 2026]` | datos sintéticos del CAT |
| `fdd-datos muestras generar` | 52 exportaciones de muestra en `var/carpetas/` |
| `fdd-datos vector perfiles` | recalcula los perfiles de departamento |
| `fdd-datos vector exportacion <archivo_id>` | vectoriza una exportación y propone destino |
| `fdd-datos vector todo` | lo mismo para todas las que no están decididas |
| `fdd-datos vector evaluar [--contra-plantilla]` | validación dejando uno fuera |
| `fdd-datos vector buscar "pregunta" [-k 5 --departamento QUA]` | búsqueda semántica |
| `fdd-datos demo` | todo lo anterior de cero |

`--sin-modelo` usa embeddings de prueba sin Ollama (solo para tests). `--modelo` cambia el
modelo de Ollama; si tiene otra dimensión, hay que cambiar `FDD_EMBED_DIM` y `vector(1024)` en
`db/schema/030_vectorizacion.sql`.

## Tests

```bash
uv run pytest            # 42 tests contra fdd_test; los de Ollama se saltan si no está en marcha
uv run pytest -m ollama  # solo los del modelo real
```

Cubren las reglas de la base, las proporciones de los datos sintéticos, que agrupar o filtrar
no cambia los totales, la extracción de los tres formatos y el flujo de vectorización.
