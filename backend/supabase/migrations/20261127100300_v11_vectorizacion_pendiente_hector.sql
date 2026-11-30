-- Vectorización y enrutado (E-R v1.1, figura 10)
-- Autor: Boubacar Seck · 27/11/2026, a partir del E-R v1.1 de Izan
-- ESTADO: PENDIENTE DE HÉCTOR (él monta pgvector y las tablas). Está aquí
-- para que la API y los tests funcionen; si Héctor la cambia, manda la suya.
--
-- Diferencias con la figura 10:
--   · propuesta_destino.archivo_id apunta a `archivo` (no solo a `exportacion`)
--     para que un archivo externo se pueda «Canviar» a mano aunque no tenga vector.
--   · departamento_propuesto_id y puntuacion admiten null por ese mismo caso.
--   · Un archivo tiene como mucho una propuesta (unique).
--   · Valores de estado_propuesta: pendiente, confirmado, cambiado.
--   · La dimensión 1024 vale para bge-m3 y multilingual-e5-large; nomic-embed-text da 768.

create extension if not exists vector with schema public;

create type cat.tipo_fragmento   as enum ('titulo', 'resumen', 'cuerpo', 'tabla');
create type cat.estado_propuesta as enum ('pendiente', 'confirmado', 'cambiado');

create table cat.fragmento (
  archivo_id        bigint not null references cat.exportacion(archivo_id) on delete cascade,
  orden             smallint not null,
  tipo              cat.tipo_fragmento not null default 'cuerpo',
  texto             text not null,
  embedding         public.vector(1024) not null,
  modelo_embedding  text not null,
  creado_en         timestamptz not null default now(),
  primary key (archivo_id, orden)
);

create table cat.departamento_perfil (
  departamento_id   smallint primary key references cat.departamento(id) on delete cascade,
  embedding         public.vector(1024) not null,
  modelo_embedding  text not null,
  n_muestras        integer not null default 0 check (n_muestras >= 0),
  actualizado_en    timestamptz not null default now()
);

create table cat.propuesta_destino (
  id                         bigint generated always as identity primary key,
  archivo_id                 bigint not null unique references cat.archivo(id) on delete cascade,
  departamento_propuesto_id  smallint references cat.departamento(id),
  puntuacion                 numeric(5,2) check (puntuacion between 0 and 100),
  estado                     cat.estado_propuesta not null default 'pendiente',
  departamento_final_id      smallint references cat.departamento(id),
  confirmado_por             uuid references cat.usuario(id),
  confirmado_en              timestamptz,
  modelo_embedding           text,
  creado_en                  timestamptz not null default now(),
  check ((estado = 'pendiente') = (departamento_final_id is null))
);

create index ix_propuesta_final on cat.propuesta_destino (departamento_final_id) where estado <> 'pendiente';

-- Lectura: quien puede ver el archivo. Escritura: solo la API (rol del sistema).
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
