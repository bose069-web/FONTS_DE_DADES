# API · Rutas pendientes (fuera del contrato)

09/12/2026 · Boubacar Seck

Estas rutas estaban en `openapi.yaml` (v0.3.0) pero la API no las tiene. El monkey test de Izan
(4/12) las marcó como 404/405, así que salen del contrato hasta que se hagan. El diseño original
está en el historial de git (`backend/openapi.yaml` en v0.3.0).

| Ruta | Qué haría | Depende de |
|---|---|---|
| `GET /tauler` · `GET /tauler/personas/{id}` | KPIs del periodo y ficha de cada persona | Decisión 10 (R5) |
| `GET /hilos` · `GET /hilos/{id}/mensajes` · `POST /mensajes` · `POST /mensajes/{id}/leido` | Missatgeria | B7: si el CAT usa Teams no se hace |
| `GET` / `POST /informes/{id}/versiones/{n}/comentarios` · `PATCH /comentarios/{id}` | Comentarios del revisor por sección | Decisión 1 (R5): tabla `comentario_revision` |
| `POST /archivos` | Subir un CSV o Excel de datos para un informe | Informes con datos propios (fuera del MVP) |
| `PATCH /archivos/{id}` | Corregir a mano la clasificación de un archivo | OCR de Izan y Marco |

Mientras tanto, la maqueta saca el Tauler de sus propios datos y los avisos automáticos
(lote nuevo, archivo retornado) ya se guardan en la tabla `mensaje`.
