# Integración en el backend: vectorización y enrutado de exportaciones

Para revisar: Bouba (backend). Preparado por: Izan (ETL).
Rama: `izan/etl-datos`. Nada de esto está en `main` todavía.

## Qué hace y qué tiene que hacer el backend

Cuando un usuario exporta un informe (F8) a PDF, Excel o Word, el texto del archivo se
trocea, cada trozo se convierte en un vector con un modelo local (bge-m3 en Ollama) y se
propone a qué departamento va. El usuario confirma o corrige, y el sistema aprende de esa
decisión.

El backend tiene que hacer cuatro cosas:

| # | Cuándo | Qué llamar |
|---|---|---|
| 1 | Una vez, al instalar | `actualizar_perfiles()` |
| 2 | Justo después de exportar | `procesar_exportacion()` |
| 3 | Cuando el usuario elige departamento | `decidir()` |
| 4 | Cuando el modelo de texto necesita contexto | `buscar()` |

Todo está en el paquete Python `fdd_datos` (carpeta `etl/`). El cálculo lo hace la base de
datos y el paquete: el backend solo tiene que llamarlo y enseñar el resultado.

## Requisitos

- PostgreSQL 17 con pgvector: `docker compose up -d` en la raíz (puerto 5433, usuario
  `fdd`, contraseña `fdd`). El esquema está en `db/schema/` (ver `db/README.md`).
- Ollama con el modelo: `ollama pull bge-m3` (puerto 11434).
- Python 3.12 y `uv sync` dentro de `etl/`.
- El backend y el paquete tienen que ver **el mismo disco**: `vectorizar()` lee el archivo
  exportado de `carpeta.ruta / archivo.nombre_archivo`.

Configuración por variables de entorno (todas tienen valor por defecto, ver `.env.example`):
`FDD_DATABASE_URL`, `FDD_OLLAMA_URL`, `FDD_EMBED_MODELO`, `FDD_EMBED_DIM`, `FDD_MARGEN_MINIMO`.

## 1. Arranque (una vez)

Sin perfiles de departamento, `procesar_exportacion()` falla con `LookupError`. Al instalar,
o después de `db reset`:

```python
from fdd_datos import db, vector

with db.transaccion() as conn:
    vector.actualizar_perfiles(conn)   # crea los 6 perfiles a partir de su descripción
```

Desde la terminal es lo mismo: `uv run fdd-datos vector perfiles`.

## 2. Al exportar (F8)

Orden de las operaciones:

1. El backend guarda el archivo en la carpeta del usuario.
2. El backend inserta `archivo` y `exportacion` (enlazada a la `version_informe` de la que
   sale) y **hace commit**.
3. Después, en **otra transacción**, llama a `procesar_exportacion()`:

```python
with db.transaccion(usuario_id=uid) as conn:
    p = vector.procesar_exportacion(conn, archivo_id)
```

Devuelve un objeto `Propuesta`:

| Campo | Tipo | Ejemplo | Significado |
|---|---|---|---|
| `id` | int | `19` | id de la fila en `propuesta_destino` |
| `archivo_id` | int | `19` | |
| `departamento` | str o `None` | `"QUA"` | departamento propuesto; `None` = **«revísala»** |
| `puntuacion` | float | `0.7937` | parecido con el primero (de -1 a 1) |
| `margen` | float | `0.2882` | ventaja del primero sobre el segundo |
| `puntuaciones` | dict | `{"QUA": 0.79, "EXP": 0.51, …}` | los 6 departamentos, de más a menos |

**Por qué en otra transacción:** si Ollama no responde o el archivo no tiene texto, la
exportación no debe deshacerse. El archivo queda sin propuesta (`estado_clasificacion =
'pendiente'`) y se puede volver a intentar más tarde con la misma llamada. Si ya había una
propuesta abierta, se sustituye; las que ya están decididas no se tocan.

**Tiempo:** unos 0,2 s por exportación en un Mac (52 exportaciones en unos 10 s). Se puede
hacer en la misma petición o en segundo plano; lo decide el backend.

## 3. Pantalla de confirmación y decisión

Qué enseñar al usuario:

- Si `departamento` tiene valor: «Este informe va a **Qualitat**. ¿Confirmas?», con la
  opción de elegir otro.
- Si `departamento` es `None`: «No está claro a qué departamento va. Elige uno.» Se pueden
  enseñar los dos o tres primeros de `puntuaciones` como sugerencia.

Cuando el usuario elige:

```python
with db.transaccion(usuario_id=uid) as conn:
    estado = vector.decidir(conn, propuesta_id, uid, "QUA")   # "confirmado" o "corregido"
```

- `confirmado`: ha aceptado lo propuesto. `corregido`: ha elegido otro (o la propuesta
  estaba en blanco).
- La base, por trigger, clasifica el archivo (`archivo.departamento_id`,
  `estado_clasificacion = 'clasificado'`) y lo guarda en `auditoria` con quién decidió.
- **Permisos:** `decidir()` no comprueba quién puede decidir. Eso lo tiene que comprobar el
  backend antes de llamar (¿el autor?, ¿cualquiera del departamento?, ¿el revisor?).
  **Pendiente de decidir.**

## 4. Recalcular perfiles (aprender)

Cada decisión hace que el perfil de ese departamento se parezca más a sus documentos reales,
pero solo cuando se recalcula:

```python
with db.transaccion() as conn:
    vector.actualizar_perfiles(conn)   # devuelve {"EXP": 16, "QUA": 10, …} (muestras por departamento)
```

Hay dos opciones, **pendientes de decidir**: después de cada decisión (más al día, cuesta poco
con este volumen) o con una tarea programada una vez al día (más simple). Las propuestas que
ya existen no se recalculan.

## 5. Búsqueda para el modelo de texto (RAG)

Para Dani y Marco, cuando el modelo de texto necesite contexto:

```python
with db.transaccion() as conn:
    trozos = vector.buscar(conn, "¿Cuánto se ha facturado a las industrias?", k=5)
    # [(archivo_id, texto, similitud), …] de más a menos parecido
    trozos = vector.buscar(conn, pregunta, k=5, departamento="QUA")   # solo de un departamento
```

Ojo: encuentra bien el **tema**, pero no condiciones exactas como fechas o «el mes con más».
Para cifras exactas es mejor una consulta SQL directa a las tablas de datos.

## Errores que puede recibir el backend

| Situación | Excepción (psycopg) | SQLSTATE | Mensaje |
|---|---|---|---|
| No hay perfiles | `LookupError` | — | «No hay perfiles de departamento…» |
| La exportación no tiene texto | `ValueError` | — | «La exportación N no tiene texto que vectorizar» |
| La propuesta no existe | `LookupError` | — | «No existe la propuesta N» |
| La propuesta ya está decidida | `errors.CheckViolation` | 23514 | «FDD: la propuesta N ya está decidida» |
| Código de departamento inexistente en `decidir()` | `LookupError` | — | «No existe el departamento XXX» |
| Ollama apagado o sin el modelo | `urllib.error.URLError` / `HTTPError` | — | — |

Todas las reglas de negocio de la base (lotes, revisión, envíos) lanzan errores que empiezan
por `FDD:` con SQLSTATE 23514 (`check_violation`) o 23505 (`unique_violation`), así que se
pueden tratar como cualquier restricción. Lista completa en `db/README.md`.

## Auditoría: quién actúa

`db.transaccion(usuario_id=uid)` ya lo hace. Si el backend abre sus propias conexiones,
tiene que ejecutar esto al principio de cada transacción:

```sql
SELECT set_config('fdd.usuario_id', '<uuid del usuario>', true);
```

Si no lo hace, la acción queda en `auditoria` como del sistema (`actor_id` vacío).

## Consultas útiles para las pantallas

```sql
-- Exportaciones pendientes de decidir (incluidas las «revísala»)
SELECT a.id, a.nombre_archivo, d.codigo AS propuesto, p.puntuacion, p.detalle
FROM propuesta_destino p
JOIN archivo a ON a.id = p.archivo_id
LEFT JOIN departamento d ON d.id = p.departamento_propuesto_id
WHERE p.estado = 'propuesto'
ORDER BY p.departamento_propuesto_id NULLS FIRST, p.creado_en;

-- Exportaciones que no tienen propuesta (falló la vectorización): reintentar
SELECT e.archivo_id FROM exportacion e
WHERE NOT EXISTS (SELECT 1 FROM propuesta_destino p WHERE p.archivo_id = e.archivo_id);
```

## Si el backend no es Python

El paquete se puede usar de tres formas; **hay que elegir una**:

1. **Importarlo**, si el backend es Python (lo más directo).
2. **Llamar a la terminal**: `uv run fdd-datos vector exportacion <archivo_id>` (sencillo,
   más lento y con menos control de errores).
3. **Un servicio HTTP pequeño** delante del paquete, con rutas como estas (no está hecho;
   sería poco trabajo):

| Método y ruta | Llama a |
|---|---|
| `POST /exportaciones/{archivo_id}/propuesta` | `procesar_exportacion` |
| `POST /propuestas/{id}/decision` con `{"departamento": "QUA"}` | `decidir` |
| `POST /perfiles/recalcular` | `actualizar_perfiles` |
| `GET /busqueda?q=…&k=5&departamento=QUA` | `buscar` |

## Preguntas para Bouba

1. ¿En qué lenguaje y framework va el backend? Según eso, opción 1, 2 o 3.
2. ¿Vectorizar en la misma petición de exportar o en segundo plano?
3. ¿Quién puede confirmar o corregir el departamento?
4. ¿Recalcular perfiles tras cada decisión o una vez al día?
5. ¿El backend y el paquete comparten disco para leer los archivos exportados?

## Cómo probarlo en local

```bash
docker compose up -d
ollama pull bge-m3
cd etl && uv sync
uv run fdd-datos demo          # esquema, datos, 52 exportaciones, enrutado y evaluación
uv run pytest                  # 44 tests
```
