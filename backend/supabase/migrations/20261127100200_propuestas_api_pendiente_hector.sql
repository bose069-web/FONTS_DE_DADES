-- Columnas que la API necesita y que el esquema v1.0 todavía no tiene.
-- Autor: Boubacar Seck · 27/11/2026
-- ESTADO: PENDIENTE DE HÉCTOR (puntos 4, 6, 9, 11 y 13 de propuesta-decisiones-R5.md).
-- Si Héctor lo resuelve de otra forma, se cambia la API, no al revés.

-- 6 y 13 · Cada versión guarda todos sus parámetros (periodo incluido) y las
-- referencias de cada cifra del resumen a su celda (regla 3 y regla 4).
alter table cat.version_informe
  add column if not exists parametros          jsonb not null default '{}'::jsonb,
  add column if not exists resumen_referencias jsonb not null default '[]'::jsonb;

-- F5 · Lo que se propone se guarda con el cambio, para poder confirmarlo tal cual.
alter table cat.cambio
  add column if not exists parametros_propuestos jsonb,
  add column if not exists interpretacion        jsonb not null default '[]'::jsonb;

-- 9 · Nota y plazo para el revisor.
alter table cat.lote_revision
  add column if not exists mensaje      text,
  add column if not exists fecha_limite date;

-- 4 · Un envío de la interfaz = varias filas de `envio` (una por destinatario)
-- que comparten código E-AAAA-NNN. Es la versión mínima de la propuesta 4.
alter table cat.envio
  add column if not exists codigo     text check (codigo ~ '^E-\d{4}-\d{3}$'),
  add column if not exists enviado_en timestamptz,
  add column if not exists error      text;
create index if not exists ix_envio_codigo on cat.envio (codigo);

-- 11 · La redactora del lote prepara el envío (pantalla Enviaments).
-- La política v1.0 solo deja al revisor.
drop policy if exists envio_alta on cat.envio;
create policy envio_alta on cat.envio
  for insert to authenticated
  with check (cat.es_redactor_de(lote_id) or cat.es_revisor_de(lote_id) or cat.tiene_rol('admin'));

drop policy if exists envio_actualiza on cat.envio;
create policy envio_actualiza on cat.envio
  for update to authenticated
  using (cat.es_redactor_de(lote_id) or cat.es_revisor_de(lote_id) or cat.tiene_rol('admin'))
  with check (cat.es_redactor_de(lote_id) or cat.es_revisor_de(lote_id) or cat.tiene_rol('admin'));

-- La redactora tiene que poder crear el lote y sus filas `incluye`,
-- pero en v1.0 no hay política de lectura de `plantilla_informe`, `departamento`
-- ni `comarca` porque no tienen RLS: no hace falta nada más.

-- 14 · ERROR en v1.0 (encontrado con los tests): validar_lote() y
-- validar_archivo_en_lote() leen usuario_rol / incluye con los permisos de quien
-- inserta. Con RLS, la redactora solo ve SUS roles, así que el trigger dice
-- «no tiene rol de revisor» y NADIE puede crear un lote. Se pasan a security definer.
alter function cat.validar_lote() security definer set search_path = cat, public;
alter function cat.validar_archivo_en_lote() security definer set search_path = cat, public;
alter function cat.bloquear_decision_enviada() security definer set search_path = cat, public;
