-- Vectorización y enrutado (E-R v1.1)
-- Tablas IGUALES a las de Izan (db/schema/030_vectorizacion.sql y la regla de 040_reglas.sql),
-- puestas en el esquema `cat` de Héctor y con lectura por RLS.
-- Autor: Boubacar Seck · 30/11/2026, a partir del ETL de Izan.
-- ESTADO: elegida por el equipo (01/12/2026) en lugar de la versión con
-- pendiente/cambiado. De la revisión de Héctor (30/11) se mantiene:
--   · pgvector en `public` (si se activó desde el panel, se mueve).
--   · fragmento.archivo_id apunta a `archivo(id)`, para vectorizar también los
--     archivos subidos (OCR). propuesta_destino sigue colgando de una exportación.
--
-- Quién escribe:
--   · fragmento, departamento_perfil, propuesta_destino → el paquete `fdd_datos` de Izan,
--     llamado por la API (con el rol del sistema). Los usuarios solo leen.
--   · Una propuesta decidida no se reabre; al decidirla, el archivo queda clasificado.
--   · «Desfés» en la API = borrar la decisión (si el archivo no se ha enviado) y volver a proponer.

-- pgvector tiene que estar en `public` (la API y el ETL usan ::vector).
do $$
begin
  if exists (select 1 from pg_extension where extname = 'vector'
             and extnamespace <> 'public'::regnamespace) then
    alter extension vector set schema public;
  end if;
end $$;
create extension if not exists vector with schema public;

create type cat.tipo_fragmento   as enum ('resumen', 'tabla', 'texto');
create type cat.estado_propuesta as enum ('propuesto', 'confirmado', 'corregido');

create table cat.fragmento (
  archivo_id        bigint not null references cat.archivo (id) on delete cascade,
  orden             smallint not null check (orden >= 0),
  tipo              cat.tipo_fragmento not null,
  texto             text not null check (length(texto) > 0),
  embedding         public.vector(1024) not null,
  modelo_embedding  text not null,
  creado_en         timestamptz not null default now(),
  primary key (archivo_id, orden)
);

create table cat.departamento_perfil (
  departamento_id   smallint primary key references cat.departamento (id) on delete cascade,
  embedding         public.vector(1024) not null,
  modelo_embedding  text not null,
  n_muestras        integer not null check (n_muestras >= 0),
  actualizado_en    timestamptz not null default now()
);

create table cat.propuesta_destino (
  id                         bigint generated always as identity primary key,
  archivo_id                 bigint not null references cat.exportacion (archivo_id) on delete cascade,
  departamento_propuesto_id  smallint references cat.departamento (id),  -- nulo = «revísala»
  puntuacion                 numeric(5, 4) not null check (puntuacion between -1 and 1),
  estado                     cat.estado_propuesta not null default 'propuesto',
  departamento_final_id      smallint references cat.departamento (id),
  confirmado_por             uuid references cat.usuario (id),
  confirmado_en              timestamptz,
  detalle                    jsonb not null default '{}'::jsonb,       -- puntuación por departamento y margen
  creado_en                  timestamptz not null default now(),
  check ((estado = 'propuesto') = (departamento_final_id is null)),
  check ((estado = 'propuesto') = (confirmado_por is null)),
  check ((estado = 'propuesto') = (confirmado_en is null)),
  check (estado <> 'confirmado' or (departamento_propuesto_id is not null
                                    and departamento_final_id = departamento_propuesto_id)),
  check (estado <> 'corregido' or departamento_propuesto_id is null
         or departamento_final_id <> departamento_propuesto_id)
);
-- Una sola propuesta abierta por exportación.
create unique index propuesta_una_abierta on cat.propuesta_destino (archivo_id) where estado = 'propuesto';
create index ix_propuesta_archivo on cat.propuesta_destino (archivo_id);
create index ix_fragmento_embedding on cat.fragmento using hnsw (embedding public.vector_cosine_ops);

-- Regla de Izan (040_reglas.sql): una decisión no se reabre y, al decidir, se clasifica el archivo.
create or replace function cat.propuesta_decision()
returns trigger
language plpgsql
security definer
set search_path = cat, public
as $$
begin
  if old.estado <> 'propuesto' and (new.estado, new.departamento_final_id)
      is distinct from (old.estado, old.departamento_final_id) then
    raise exception 'FDD: la propuesta % ya está decidida', old.id using errcode = 'check_violation';
  end if;
  if old.estado = 'propuesto' and new.estado <> 'propuesto' then
    update archivo set departamento_id = new.departamento_final_id, estado_clasificacion = 'clasificado'
    where id = new.archivo_id;
  end if;
  return new;
end;
$$;

create trigger trg_propuesta_decision before update on cat.propuesta_destino
  for each row execute function cat.propuesta_decision();

-- Lectura: quien puede ver el archivo. Escritura: solo la API con el rol del sistema.
alter table cat.fragmento           enable row level security;
alter table cat.departamento_perfil enable row level security;
alter table cat.propuesta_destino   enable row level security;

create policy fragmento_lectura on cat.fragmento
  for select to authenticated using (cat.puede_ver_archivo(archivo_id));
create policy perfil_lectura on cat.departamento_perfil
  for select to authenticated using (true);
create policy propuesta_lectura on cat.propuesta_destino
  for select to authenticated using (cat.puede_ver_archivo(archivo_id));

grant select on cat.fragmento, cat.departamento_perfil, cat.propuesta_destino to authenticated;
