# Font de Dades · Propuesta de Bouba para los 10 puntos de R5 (y B2)

27/11/2026 · Boubacar Seck (Backend)

Respuesta a los 10 puntos para decidir del documento R5 de Richard, desde el lado del backend. Cada propuesta ya está reflejada en el borrador del contrato `openapi.yaml` (B2), marcada como `x-pendiente` hasta que la cerremos con Héctor.

**Base:** `03-especificacion-funcional.md`, `propuestas/er-unificado-v1.md`, `propuestas/esquema-cat-v1.sql` (sin aprobar), `10-reparto-de-trabajo.md` y R5.

**Criterio que he seguido:** no tocar las 14 decisiones de unificación salvo cuando una regla del proyecto lo exige. Cuando hay que añadir algo, prefiero una columna a una tabla, y una tabla a un `jsonb` sin estructura.

## Resumen

| # | Punto | Propuesta | Cambia el esquema |
|---|---|---|---|
| 1 | Comentarios del revisor por sección | Tabla nueva `comentario_revision` | Sí: tabla nueva |
| 2 | Zona del archivo | `archivo.consorciado_id`; la comarca se deriva | Sí: columna |
| 3 | Sector y tipo del archivo | Catálogo `tipo_documento` con su temática | Sí: tabla + FK |
| 4 | Envío a varios destinatarios | Cabecera `envio` con código + `envio_destinatario` | Sí: toca la decisión 8 |
| 5 | Hilos de Missatgeria | Esperar a la duda 8 del CAT; si sigue, `mensaje.hilo_id` | Solo si sigue B7 |
| 6 | Periodo | En cada versión; el informe guarda el de la versión actual | Sí: columnas |
| 7 | Plantilla | `revisor_defecto_id` + enum `estado_plantilla` | Sí: columna + enum |
| 8 | Texto extraído del archivo | Tabla `archivo_texto` | Sí: tabla nueva |
| 9 | Plazo y mensaje del lote | `lote_revision.fecha_limite` y `mensaje` | Sí: columnas |
| 10 | Títulos de las secciones | Fuente única: `plantilla_informe.secciones` (tabla abajo) | Solo datos |

Además, al montar el contrato han salido **3 puntos nuevos** (11–13, al final) que también hay que cerrar.

---

## 1. Comentarios del revisor por sección

**Propuesta:** tabla nueva `comentario_revision`. La maqueta y el Figma los usan en la revisión del informe, y el revisor necesita decir *dónde* está el problema, no solo «retornado».

```sql
create table comentario_revision (
  id           bigint generated always as identity primary key,
  version_id   bigint not null references version_informe(id) on delete cascade,
  seccion      integer not null,          -- orden de la sección en plantilla_informe.secciones
  autor_id     uuid not null references usuario(id),
  texto        text not null check (length(btrim(texto)) > 0),
  respuesta_a  bigint references comentario_revision(id) on delete cascade,
  aplicado     boolean not null default false,
  creado_en    timestamptz not null default now()
);
```

- `incluye.comentario` se queda como está: es el motivo obligatorio para retornar el archivo (regla 5). Los comentarios por sección son el detalle.
- RLS: lo ven el autor del informe y el revisor del lote que lo contiene (reusar `puede_ver_informe`).
- API: `GET/POST /informes/{id}/versiones/{numero}/comentarios` y `PATCH /comentarios/{id}`.

## 2. Zona del archivo

**Propuesta:** añadir `archivo.consorciado_id` (FK a `consorciado`, que ya tiene `comarca_id`). La IA devuelve municipios (Reus, Vila-seca…); un municipio es un consorciado, así que no hace falta una tabla nueva.

- Al clasificar, el backend busca el municipio que devuelve la IA en `consorciado` (por nombre normalizado). Si lo encuentra, rellena `consorciado_id` y `comarca_id`. Si no, deja los dos a `null` y marca `requiere_revision = true`.
- `comarca_id` se mantiene en `archivo` para filtrar rápido y para los documentos que solo hablan de una comarca.
- Encaja con la duda 1 del E-R: si el CAT confirma una «zona operativa», se añade a `consorciado` y `punto_entrega`, no a `archivo`.

## 3. Sector y tipo del archivo

**Propuesta:** un catálogo `tipo_documento` y una sola FK en `archivo`. La temática (lo que la maqueta llama «sector») cuelga del tipo, así que no se pueden contradecir.

```sql
create type tematica as enum ('qualitat','reactius','explotacio','sequera','facturacio','energia','inversions','altres');

create table tipo_documento (
  id        smallint generated always as identity primary key,
  codigo    text not null unique,   -- analitica_aigua_tractada, part_reactius, incidencia_xarxa, nota_sequera...
  nombre    text not null,
  tematica  tematica not null
);

alter table archivo add column tipo_documento_id smallint references tipo_documento(id);
-- archivo.tipo (texto libre) se mantiene una fase y luego se retira (regla de compatibilidad de 10 §5)
```

Responde también a la duda 5 del E-R (texto libre o catálogo): catálogo, porque se filtra por él.

## 4. Envío a varios destinatarios

**Propuesta:** cabecera de envío con código propio y una fila por destinatario. Es lo que hace la maqueta (`E-2026-001` sale a Reus y a Salut a la vez) y lo que necesita Enviaments para agrupar.

```sql
-- envio pasa a ser la cabecera
alter table envio add column codigo text unique check (codigo ~ '^E-\d{4}-\d{3}$');
alter table envio drop column destinatario_id;   -- con ventana de transición
alter table envio drop column estado;            -- pasa al destinatario

create table envio_destinatario (
  envio_id         bigint not null references envio(id) on delete cascade,
  destinatario_id  bigint not null references destinatario(id) on delete restrict,
  estado           estado_envio not null default 'preparado',
  enviado_en       timestamptz,
  error            text,
  primary key (envio_id, destinatario_id)
);
-- envio_archivo no cambia: los archivos son del envío, no de cada destinatario
```

- Toca la decisión 8 del E-R («un envío por lote y destinatario»). La trazabilidad de qué archivo salió y a quién se mantiene: `envio_archivo × envio_destinatario`.
- «Un destinatario con envíos no se puede borrar» sigue funcionando: el `on delete restrict` pasa a `envio_destinatario`.
- API: `POST /envios` con `archivos_ids[]` y `destinatarios_ids[]`; la respuesta trae el estado por destinatario.

## 5. Hilos de Missatgeria

**Propuesta:** no modelarlo todavía. B7 depende de la duda 8 del CAT (si ya usan Teams o correo, Missatgeria sobra). Si sigue adelante, basta con una columna:

```sql
alter table mensaje add column hilo_id bigint references mensaje(id);  -- null = mensaje que abre el hilo
```

El asunto, el informe y el lote ya están en el mensaje raíz. En el contrato, las rutas de `/hilos` y `/mensajes` van marcadas `x-opcional`.

## 6. Periodo

**Propuesta:** el periodo va **en cada versión**. La regla 3 dice que cada versión guarda sus parámetros, y «Últim trimestre» es un cambio que se confirma como cualquier otro, así que tiene que poder deshacerse.

```sql
alter table version_informe add column periodo_inicio date, add column periodo_fin date;
-- informe.periodo_inicio/periodo_fin se quedan como copia de la versión actual (para listar y filtrar),
-- y los mantiene un trigger al confirmar un cambio o recuperar una versión.
```

Como consecuencia, `tipo_cambio` necesita el valor `periodo` (ver punto 13).

## 7. Plantilla

**Propuesta:**

```sql
alter table plantilla_informe add column revisor_defecto_id uuid references usuario(id);
create type estado_plantilla as enum ('esborrany', 'activa', 'inactiva');
alter table plantilla_informe add column estado estado_plantilla not null default 'activa';
-- activa (boolean) convive una fase y luego se retira
```

- «Esborrany» no es «inactiva»: la plantilla existe pero no se puede usar para generar informes. El backend devuelve `422` si se intenta crear un informe con una plantilla que no está `activa`.
- El revisor por defecto solo **propone** el revisor al crear el lote; la redactora puede cambiarlo, y la regla «el revisor no puede ser el redactor» sigue mandando.
- Añadir también `tipo_informe` (`dades` o `text`): la maqueta lo usa (`kind`) para pintar tabla o secciones, y no se puede deducir solo del nombre.

## 8. Texto extraído del archivo

**Propuesta:** tabla aparte, para no cargar `archivo` (que se lista a menudo) con textos largos.

```sql
create table archivo_texto (
  archivo_id   bigint primary key references archivo(id) on delete cascade,
  texto        text not null,
  motor        text not null,          -- directo, tesseract, paddleocr, paddleocr-vl
  extraido_en  timestamptz not null default now()
);
```

Lo necesita I7 (validar la salida de la IA contra el texto original). La API no lo devuelve en el listado; la ficha solo dice si existe (`texto_disponible`) y cada campo extraído trae su `fuente` y si se validó contra el texto.

## 9. Plazo y mensaje del lote

**Propuesta:** dos columnas en el lote.

```sql
alter table lote_revision add column fecha_limite date, add column mensaje text;
```

El mensaje es la nota de la redactora al revisor al crear el lote. Si sigue B7, además se manda como mensaje con `lote_id`, pero el dato vive en el lote.

## 10. Títulos de las secciones

**Propuesta:** una sola fuente, `plantilla_informe.secciones`, que se carga en el seed y la maqueta lee de ahí. Para elegir títulos:

| Plantilla | Propuesta | Motivo |
|---|---|---|
| Sequera | Resum · Reserves · Restriccions per municipi · Aigua regenerada | Son los del Figma 4K y la maqueta |
| Memòria anual | Resum executiu · KPIs · Explotació · Qualitat · Facturació · Energia · Inversions · Actuacions · Annexos | Son 9, como dice la plantilla; los 4 de la maqueta se quedan cortos |
| Qualitat | Resum · Paràmetres · Punts de mostreig · Incidències | Une los dos: la maqueta tiene puntos de mostreo y el esquema parámetros |
| Facturació | Resum · Per consorciat · Desviacions · Impagats | Une los dos |
| Inversions | Resum · Obres en curs · Desviacions | Ya coinciden |

Los títulos son *copy*: la última palabra es de Richard (diseño y textos), y el contenido de cada sección lo valida Izan con sus datos. Errata del esquema: «Gráfic» → «Gràfic».

---

## Puntos nuevos que salen del contrato (B2)

### 11. ¿Quién lanza el envío?

Hay una contradicción entre documentos:

- `03` (§1 y §3.5) y la maqueta: **la redactora** prepara el envío de lo aprobado.
- E-R v1.0 (§5, política `envio_alta`): «un envío lo lanza **su revisor**».

**Propuesta:** la redactora del lote, como en la especificación y la maqueta. El revisor ya ha hecho su parte al aprobar. Hay que cambiar la política `envio_alta`. En el contrato, `POST /envios` está marcado para `redactor` y `x-pendiente`.

### 12. Estados: claves del esquema o textos de pantalla

`10` §5 pone como contrato los textos de pantalla (`esborrany`, `a la carpeta`, `en revisió`…), pero el esquema usa claves en castellano (`borrador`, `generado`, `en_revision`…).

**Propuesta:** la API usa las **claves del esquema**, y el frontend pone el texto en catalán o castellano con `t()`. Es lo mismo que propone Richard en R5. La tabla de equivalencias está en `EstadoInforme` del contrato. Si estáis de acuerdo, actualizo `10` §5.

### 13. Columnas que pide el contrato y el esquema no tiene

Para cumplir las reglas 3 y 4, `version_informe` necesita algo más que `filtros`, `agrupacion`, `tabla` y `resumen`:

| Columna | Para qué | Regla |
|---|---|---|
| `periodo_inicio`, `periodo_fin` | Punto 6 | 3 |
| `periodo_comparado` (jsonb) | «Compara amb octubre 2025» | 3 |
| `resumen_referencias` (jsonb) | Une cada cifra del resumen con su celda | 4 |
| `secciones` (jsonb) | Texto por sección en informes de tipo `text` | — |
| `punts_clau` (jsonb) | Cifras clave con la sección de la que salen (R7 punto 12) | 4 |
| `origen` (`generado`, `cambio`, `recuperado`) | Saber de dónde sale cada versión | 3 |

Y `tipo_cambio` necesita el valor `periodo`.

---

## Siguiente paso

1. Héctor y yo cerramos los puntos 1–13 (si hay acuerdo, Héctor los pasa a una migración sobre `esquema-cat-v1.sql`).
2. Actualizo `openapi.yaml` con lo que se decida y quito los `x-pendiente`.
3. Richard revisa el contrato desde el frontend (le toca probar lo mío: §6 de `10`).
4. Con el contrato cerrado, empiezo B3 (trigger `auth.users → usuario`) y B4 (endpoints de informes).

## 14. Error en el esquema v1.0: nadie puede crear un lote (encontrado con los tests, 27/11)

`validar_lote()` comprueba en `usuario_rol` que el revisor tiene el rol `revisor`, pero se ejecuta con los permisos de quien inserta. Con RLS, la redactora solo ve **sus** roles, así que el trigger siempre dice «no tiene rol de revisor». Lo mismo pasa con `validar_archivo_en_lote()` y `bloquear_decision_enviada()`.

```sql
alter function cat.validar_lote() security definer set search_path = cat, public;
alter function cat.validar_archivo_en_lote() security definer set search_path = cat, public;
alter function cat.bloquear_decision_enviada() security definer set search_path = cat, public;
```

## 15. `insert ... returning` en `envio` falla con RLS

La política de lectura `envio_participantes` usa `participa_en_envio(id)`, que vuelve a leer `envio`. Dentro del mismo INSERT la fila nueva todavía no se ve, así que `returning` da error de RLS. La API ya lo evita (inserta y luego lee). Si Héctor quiere arreglarlo en la base: `using (cat.participa_en_lote(lote_id) or cat.tiene_rol('admin'))`, que mira el lote y no la fila de `envio`.
