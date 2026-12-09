# Font de Dades · API (backend)

Boubacar Seck · 27/11/2026 · tareas B1–B6 y servicio de departamento propuesto.

Python 3.12+ · FastAPI · PostgreSQL/Supabase con las políticas RLS de Héctor · paquete `fdd_datos` de Izan (../etl) para el departamento propuesto · 51 tests contra un Postgres real.

## Arrancar

```bash
pip install -r requirements.txt
cp .env.example .env        # rellenar con los datos de Supabase
uvicorn app.main:app --reload
# http://localhost:8000/docs  ·  contrato acordado: openapi.yaml (v0.2.1)
```

## Base de datos (orden de las migraciones)

1. `supabase/migrations/` (en el Supabase del equipo, desde el SQL Editor: ver `docs/supabase-cambio-v11.md` antes de usar `supabase db push`):
   - `20261126000000_esquema_v1.sql` · esquema v1.0 de Héctor (`esquema-cat-v1.sql`).
   - `…100000_b1_permisos_api.sql` · permisos de `authenticated` sobre el esquema `cat`.
   - `…100100_b3_auth_usuario.sql` · trigger `auth.users → cat.usuario` (B3).
   - `…100200_propuestas_api.sql` · columnas y políticas de los puntos 4, 6, 9, 11, 13, 14 de la propuesta R5.
   - `…100300_v11_vectorizacion.sql` · pgvector (en `public`) y las tablas de vectorización de Izan (`db/schema/030`) en `cat`, con RLS. `fragmento.archivo_id` apunta a `archivo`.
   - `…20261130100000_retornado_sale_del_lote_pendiente_hector.sql` · un archivo retornado se puede revisar en un lote nuevo. Aplicada en Supabase el 01/12; **pendiente de que la revise Héctor.**
   - En Postgres local, antes de todo, `tests/sql/00_stub_supabase.sql` (imita `auth.users` y los roles). **En Supabase no se aplica.**
2. `supabase/seed.sql` · datos **sintéticos** (5 usuarios de demo, 12 consorciados, 22 meses de suministro). Se genera con `python scripts/generar_seed.py`.

## Cómo funciona la seguridad

La API valida el token de Supabase Auth y, en cada petición, abre una transacción con `set local role authenticated` y el `sub` del token. Así se aplican **las mismas políticas RLS** que si se entrase desde Supabase. Lo que hace el sistema (auditoría, avisos en Missatgeria, propuestas de departamento) va en `ctx.sistema()`, dentro de la misma transacción.

## Qué hay

| Tarea | Dónde | Tests |
|---|---|---|
| B1 · Supabase y conexión | `.env.example`, `app/config.py`, migración de permisos | — |
| B3 · `auth.users → usuario` | migración `b3_auth_usuario` | `test_b3_auth.py` (4) |
| B4 · Informes F1–F8 | `app/rutas/informes.py`, `calculo.py`, `interprete.py`, `resumen.py`, `exportar.py` | `test_b4_informes.py` (17) |
| B5 · Lotes, decisiones, envíos, destinatarios | `app/rutas/lotes.py` | `test_b5_lotes_envios.py` (10) |
| B6 · Validación y errores ca/es | `app/errores.py` | `test_b6_errores.py` (9) |
| Departamento propuesto (con `fdd_datos` de Izan) | `app/vectorizacion.py`, rutas en `app/rutas/archivos.py` | `test_vectorizacion.py` (10) |

Reglas del proyecto que cumple el código:

- **La tabla la calcula el código** (`calculo.py`); la IA solo redacta el resumen.
- Si se configura Ollama, el texto de la IA se descarta si tiene alguna cifra que no esté en la tabla.
- Cada versión guarda sus parámetros, y recuperar una versión crea una nueva.
- Cada cifra del resumen lleva su referencia a la celda de la que sale.
- Solo se envían archivos aprobados.
- La IA es local (Ollama).
- Los errores salen en catalán y castellano.
- Los datos son sintéticos y los envíos están en modo simulado.

## Tests

Necesitan un PostgreSQL 15+ con la extensión pgvector y el usuario `postgres`/`postgres` en localhost:

```bash
pytest -q        # 51 passed
```

## Qué falta (no es mío o depende de decisiones)

- **B7 Missatgeria:** depende de la duda 8 (Teams). Los avisos automáticos ya se guardan en `mensaje`.
- **Tauler, comentarios de revisión y fichas por persona:** dependen de las decisiones 1 y 10 de R5.
- **OCR y clasificación de archivos:** ETL de Izan. La API solo registra los archivos nuevos de la carpeta.
- **Vectorizar:** lo hace el paquete de Izan, llamado por la API después de exportar (`EMBEDDINGS=ollama` con bge-m3, o `hashing` para pruebas).
- **Informes con secciones (Sequera, Memòria…):** el MVP es «Subministrament mensual» (alcance del 17/11).
- **Datos de CSV/Excel subidos (`archivo_datos_id`):** de momento se usan los datos cargados del CAT.

## Monkey test (Izan, 4/12) · arreglado el 9/12

| Fallo | Arreglo | Test |
|---|---|---|
| 1–2 · ids enormes → «out of range» (500) | Cualquier error de datos de Postgres (rango, NUL, uuid) → 422 `VALIDACION` | `test_monkey.py` |
| 3–4 · rutas `/v1/...` raras caían en el servidor de la web | `/v1/...` desconocida → 404 `NO_ENCONTRADO` en JSON | `test_monkey.py` |
| 5–7 · carácter NUL (`\u0000`) | 422 `VALIDACION` | `test_monkey.py` |
| 8 · **seguridad**: una carpeta podía apuntar fuera del almacén (`..`, `\\srv\...`) | Carpetas solo como `/a/b` dentro de `ALMACEN_DIR` (`app/rutas_disco.py`); exportar, sincronizar, descargar y vectorizar lo comprueban | `test_monkey.py` |
| Exportar dos veces → `FileExistsError` | Nombre libre en la base y en el disco; nunca sobrescribe | `test_monkey.py` |
| Contrato: listas, campos y 6 rutas sin hacer | `openapi.yaml` 0.4.0: listas como arrays, campos que faltaban, errores en cada ruta; lo no hecho va a `docs/api-pendiente.md` | Schemathesis |

Encontrados al repetirlo: el admin podía desactivarse a sí mismo y quedarse el equipo sin admin, y se podía
quitar el rol a quien tenía lotes en marcha (luego daba 500). Ahora responde 409.
Cualquier otro error inesperado sale como `ERROR_INTERNO` en catalán, sin traza.

Schemathesis (semilla `20261204`, como nvalls y como lsoler): **0 errores 500** y todas las respuestas
cumplen el contrato. Única excepción esperada: `POST /usuarios` responde 503 en local porque no hay Supabase.
