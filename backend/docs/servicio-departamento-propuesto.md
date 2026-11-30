# Font de Dades · Servicio de departamento propuesto (vectorización)

27/11/2026 · Boubacar Seck (Backend)

Mi parte del reparto de la vectorización que propuso Izan el 27/11: **el servicio que propone el departamento** de cada archivo antes de enviarlo. Sale del modelo **E-R v1.1** (fig. 10: `fragmento`, `departamento_perfil`, `propuesta_destino`) y de lo que ya enseña la maqueta v1.0 de Richard (tarjeta «Per enviar» en Enviaments).

Las rutas están en `openapi.yaml` v0.2.1 y el código en `app/vectorizacion.py`, etiqueta **Departament suggerit**.

## 1. Quién hace qué

| Parte | Quién | Qué entrega |
|---|---|---|
| Trocear y vectorizar cada exportación | Izan (ETL) | Filas en `fragmento` |
| pgvector, tablas e índice | Héctor (BD) | Migración v1.1 |
| Modelo de embeddings y medir aciertos | Dani y Marco | Modelo elegido + % de acierto |
| **Proponer el departamento, confirmar, cambiar, deshacer y aprender** | **Bouba (backend)** | **Este servicio** |
| Sugerencia con Confirma / Canvia | Richard (front) | Hecho en la maqueta v1.0 (`sugDept()`) |

## 2. Cómo propone

1. **Vector del archivo:** media de los `embedding` de sus fragmentos, normalizada (norma 1). Si algún fragmento es de tipo título o resumen, cuenta el doble (**suposición**: depende de los `tipo_fragmento` que defina Izan).
2. **Comparar:** similitud del coseno contra el `embedding` de cada fila de `departamento_perfil`. Con pgvector:

   ```sql
   select departamento_id, 1 - (embedding <=> :vector_archivo) as similitud
   from departamento_perfil
   where modelo_embedding = :modelo
   order by embedding <=> :vector_archivo
   limit 2;
   ```

3. **Puntuación:** `similitud × 100`, redondeada a un decimal. Es el «% de coincidencia» que enseña la maqueta.
4. **Guardar:** una fila en `propuesta_destino` con el primero (`departamento_propuesto_id`, `puntuacion`, `estado = pendiente`). La segunda opción no se guarda: se recalcula al pedirla, porque los perfiles cambian.
5. **Umbral:** si la puntuación es menor que 75, la respuesta lleva `confianza_baja = true` y la segunda opción, y la interfaz lo pone en amarillo. El 75 va en configuración y se ajusta con las medidas de Dani y Marco.

Las cifras las calcula el código: la IA solo da los vectores (regla 2).

## 3. Cuándo se calcula

- Cuando un archivo de un lote pasa a **aprobado**. Es el momento en que entra en «Per enviar».
- Si al pedirla todavía no existe, se calcula en el momento (`GET /archivos/{id}/departamento-propuesto`).
- Si el archivo no tiene fragmentos, responde `409 SIN_VECTORIZAR`. La interfaz puede ofrecer «Canvia» igualmente, para que el envío no se quede bloqueado.

## 4. Confirmar, cambiar y deshacer

| Acción | Quién | Resultado |
|---|---|---|
| Confirma | Redactora del lote | `estado = confirmado`, `departamento_final_id = propuesto` |
| Canvia | Redactora del lote | `estado = cambiado`, `departamento_final_id = el elegido` |
| Desfés | Redactora del lote, si el archivo no se ha enviado | `estado = pendiente`, `departamento_final_id = null` |

Los demás ven la sugerencia sin botones (`puede_decidir = false`), como en la maqueta.

**Regla nueva para el envío:** no se puede enviar un archivo sin departamento decidido. `POST /envios` responde `422 DEPARTAMENTO_SIN_DECIDIR`. Es lo que ya hace la maqueta v1.0.

## 5. Cómo aprende

Cada confirmación o cambio mejora el perfil del departamento final:

- **Al decidir, deshacer o cambiar de modelo:** el perfil del departamento se recalcula entero como la media de los vectores de todos sus archivos decididos (`n_muestras` = cuántos). Es simple y no acumula errores.
- **Arranque en frío:** Izan carga las exportaciones históricas como propuestas ya `confirmado`; así entran en el perfil igual que las nuevas.

## 6. Cosas que hay que cerrar

1. **Dimensión del vector:** el E-R v1.1 pone `vector(1024)`. `bge-m3` y `multilingual-e5-large` dan 1024, pero `nomic-embed-text` da **768**. Si Dani y Marco eligen nomic, Héctor tiene que cambiar la columna.
2. **Valores de `estado_propuesta`:** el E-R no los dice. Propongo `pendiente`, `confirmado` y `cambiado`, que coinciden con «suggerit» y «canviat» de la maqueta.
3. **Un perfil por modelo:** si se cambia de modelo, los perfiles viejos no sirven. Propongo filtrar siempre por `modelo_embedding` y reprocesar con `POST /vectorizacion/reprocesar` (admin).
4. **Dónde corre:** las llamadas a Ollama (`/api/embed`) y el cálculo van en el backend, no en el navegador. IA en local (regla 6).
5. **Auditoría:** cada confirmación, cambio o deshacer va a `auditoria` (`accion = departamento_confirmado | departamento_cambiado | departamento_deshecho`).

## 7. Pruebas mínimas

1. Archivo aprobado con fragmentos → hay propuesta con puntuación entre 0 y 100.
2. Puntuación < 75 → `confianza_baja = true` y viene `alternativa`.
3. Confirmar sin `departamento_id` → `confirmado`; con otro → `cambiado`.
4. Una persona que no es la redactora del lote intenta confirmar → `403`.
5. Enviar con un archivo `pendiente` → `422 DEPARTAMENTO_SIN_DECIDIR`.
6. Deshacer un archivo ya enviado → `409`.
7. Tras confirmar, `n_muestras` del departamento sube en 1.
8. Archivo sin fragmentos → `409 SIN_VECTORIZAR`.
