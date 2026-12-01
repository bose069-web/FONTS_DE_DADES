# Font de Dades · Departamento propuesto (vectorización)

30/11/2026 · Boubacar Seck (Backend) · sustituye a la versión del 27/11

El backend ya no tiene un servicio propio: usa el paquete **`fdd_datos` de Izan** (`etl/`).
Izan explica el paquete en `docs/integracion-backend.md`; aquí va lo que hace el backend.

## Reparto

| Parte | Quién | Dónde |
|---|---|---|
| Trocear el archivo, embeddings (Ollama, bge-m3), perfiles, proponer, decidir | Izan | `etl/src/fdd_datos/vector.py`, `extraer.py` |
| Tablas `fragmento`, `departamento_perfil`, `propuesta_destino` y regla «decidida no se reabre» | Izan (tablas) · Héctor (esquema `cat`, RLS) | migración `…v11_vectorizacion_pendiente_hector.sql` |
| Cuándo se llama, quién decide, «Desfés», regla del envío, rutas de la API | Bouba | `backend/app/vectorizacion.py` |
| Confirma / Canvia / Desfés en Enviaments | Richard | `frontend/api.js` |
| Modelo y % de acierto | Dani y Marco | `fdd-datos` → `evaluar` |

## Flujo

1. **Exportar (F8):** la API guarda el archivo y la exportación. Después, en otra transacción, llama a
   `extraer` + embeddings + `proponer`. Si falla, la exportación se queda y el archivo no tiene propuesta.
2. **Pedir la propuesta:** si todavía no hay, se intenta en el momento. Sin IA o sin texto → `SIN_VECTORIZAR`
   y la redactora elige a mano.
3. **Propuesta:** el departamento más parecido, si saca al segundo un margen ≥ `MARGEN_MINIMO` (0,02).
   Si no, queda en blanco («revísala») y la API da las 3 opciones más parecidas.
4. **Decidir (solo la redactora del lote, si no se ha enviado):** `decidir` de Izan → `confirmado` o `corregido`.
   El archivo queda clasificado y se recalculan los perfiles (descripción + documentos decididos).
5. **Desfés:** se borra la decisión (para que no entrene el perfil) y se vuelve a proponer.
6. **Enviar:** cada archivo tiene que tener el departamento decidido (`DEPARTAMENTO_SIN_DECIDIR`).
   Un archivo que no es exportación (sincronizado de la carpeta) cuenta como decidido si está clasificado.

## Configuración

| Variable | Valor | Para qué |
|---|---|---|
| `EMBEDDINGS` | `ollama` · `hashing` · vacío | Ollama en producción; `hashing` (de Izan, sin modelo) en demo y tests; vacío = sin IA |
| `OLLAMA_URL` | `http://localhost:11434` | Donde está Ollama |
| `MODELO_EMBEDDING` | `bge-m3` | 1024 dimensiones, como `vector(1024)` |
| `MARGEN_MINIMO` | `0.02` | Por debajo, «revísala» |

## Pendiente

1. **Un solo esquema:** la app usa el de Héctor (`cat`, RLS); Izan tiene otro completo en `db/`. Hay que quedarse con uno.
2. **Códigos de departamento:** Izan usa `EXP`, `QUA`…; Héctor `explotacio`, `qualitat`… El backend traduce las
   descripciones de Izan; Héctor tiene además `obres`, que Izan no tiene (le he puesto una descripción provisional).
3. **Dimensión:** si se elige un modelo que no da 1024 (nomic-embed-text da 768), hay que cambiar la columna.
