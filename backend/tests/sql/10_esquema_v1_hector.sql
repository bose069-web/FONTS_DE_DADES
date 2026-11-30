-- ============================================================
-- Font de Dades · Esquema unificado v1.0
-- Consorci d'Aigües de Tarragona
-- PostgreSQL 15+ / Supabase
-- Autores: Izan Martínez, Héctor López (base v0.5 y v2)
-- Fecha: 26/11/2026
-- ============================================================
--
-- Este esquema fusiona:
--   · E-R v0.5 (18/11): usuarios, carpeta, archivos, lotes, envíos
--   · E-R v2 (16/11): informes, versiones, cambios, exportación, mensajería
--   · Datos del CAT (v2, parte 2)
--
-- Decisiones de unificación: ver er-unificado-v1.md
-- ============================================================

create extension if not exists pgcrypto;   -- gen_random_uuid()
create extension if not exists citext;     -- emails sin distinguir mayúsculas
create extension if not exists pg_trgm;    -- búsqueda difusa
-- create extension if not exists vector;   -- fase 2: búsqueda semántica

create schema if not exists cat;
set search_path = cat, public;

-- ============================================================
-- 1. TIPOS
-- ============================================================

create type idioma              as enum ('ca', 'es');
create type tema_ui             as enum ('claro', 'oscuro', 'sistema');
create type rol_usuario         as enum ('redactor', 'revisor', 'admin');
create type tipo_consorciado    as enum ('municipio', 'industria');
create type tipo_instalacion    as enum ('etap', 'bombeo', 'deposito');
create type origen_archivo      as enum ('app', 'externo');
create type estado_clasificacion as enum ('pendiente', 'clasificado', 'sin_clasificar', 'revisar');
create type estado_informe      as enum ('borrador', 'generado', 'en_revision', 'aprobado', 'retornado', 'enviado');
create type estado_lote         as enum ('abierto', 'en_revision', 'cerrado', 'anulado');
create type decision_archivo    as enum ('pendiente', 'aprobado', 'retornado');
create type estado_envio        as enum ('preparado', 'enviado', 'fallido', 'cancelado');
create type formato_export      as enum ('pdf', 'xlsx', 'docx');
create type tipo_cambio         as enum ('filtro', 'agrupacion', 'texto');
create type estado_cambio       as enum ('propuesto', 'confirmado', 'descartado');
create type tipo_destinatario   as enum ('direccion', 'junta', 'asamblea', 'sanidad', 'aca', 'consorciado', 'otro');

-- ============================================================
-- 2. ORGANIZACIÓN
-- ============================================================

create table departamento (
  id      smallint generated always as identity primary key,
  codigo  text not null unique,
  nombre  text not null unique
);

create table comarca (
  id      smallint generated always as identity primary key,
  codigo  text unique,
  nombre  text not null unique
);

-- ============================================================
-- 3. USUARIOS Y ROLES
-- ============================================================

create table usuario (
  id               uuid primary key default gen_random_uuid(),
  departamento_id  smallint references departamento(id),
  nombre           text not null,
  email            citext not null unique,
  idioma           idioma not null default 'ca',
  tema             tema_ui not null default 'sistema',
  preferencias     jsonb not null default '{}'::jsonb,
  ruta_archivador  text,
  activo           boolean not null default true,
  creado_en        timestamptz not null default now(),
  actualizado_en   timestamptz not null default now()
);

-- En Supabase, la identidad vive en auth.users:
-- alter table usuario
--   add constraint usuario_auth_fk
--   foreign key (id) references auth.users(id) on delete cascade;

create table usuario_rol (
  usuario_id  uuid not null references usuario(id) on delete cascade,
  rol         rol_usuario not null,
  primary key (usuario_id, rol)
);

-- ============================================================
-- 4. DESTINATARIOS Y PLANTILLAS
-- ============================================================

create table destinatario (
  id        bigint generated always as identity primary key,
  nombre    text not null,
  tipo      tipo_destinatario not null,
  email     citext not null,
  activo    boolean not null default true,
  creado_en timestamptz not null default now(),
  unique (email)
);

create table plantilla_informe (
  id              smallint generated always as identity primary key,
  departamento_id smallint not null references departamento(id),
  codigo          text not null unique,
  nombre          text not null,
  periodicidad    text not null check (periodicidad in ('mensual', 'trimestral', 'anual', 'eventual')),
  secciones       jsonb not null default '[]'::jsonb,  -- [{orden, titulo, tipo}]
  activa          boolean not null default true
);

create table plantilla_destinatario (
  plantilla_id    smallint not null references plantilla_informe(id) on delete cascade,
  destinatario_id bigint not null references destinatario(id) on delete restrict,
  primary key (plantilla_id, destinatario_id)
);

-- ============================================================
-- 5. CARPETA Y ARCHIVOS
-- ============================================================

create table carpeta (
  id           bigint generated always as identity primary key,
  usuario_id   uuid not null references usuario(id) on delete cascade,
  ruta         text not null,
  ultima_sync  timestamptz,
  activa       boolean not null default true,
  unique (usuario_id, ruta)
);

create table archivo (
  id                   bigint generated always as identity primary key,
  carpeta_id           bigint not null references carpeta(id) on delete cascade,
  nombre_archivo       text not null,
  ruta                 text not null,
  hash                 text,
  mime                 text,
  tamano_bytes         bigint check (tamano_bytes >= 0),
  periodo              date,
  tipo                 text,  -- analitica, reactivos, incidencia, sequia, informe...
  departamento_id      smallint references departamento(id),
  comarca_id           smallint references comarca(id),
  origen               origen_archivo not null default 'externo',
  estado_clasificacion estado_clasificacion not null default 'pendiente',
  ocr_json             jsonb,
  ocr_confianza        numeric(5,2) check (ocr_confianza between 0 and 100),
  requiere_revision    boolean not null default false,
  creado_en            timestamptz not null default now(),
  unique (carpeta_id, ruta)
);

create index ix_archivo_periodo      on archivo (periodo);
create index ix_archivo_departamento on archivo (departamento_id);
create index ix_archivo_comarca      on archivo (comarca_id);
create index ix_archivo_hash         on archivo (hash);
create index ix_archivo_pendientes   on archivo (estado_clasificacion)
  where estado_clasificacion in ('pendiente', 'revisar', 'sin_clasificar');

-- ============================================================
-- 6. INFORMES, VERSIONES Y CAMBIOS
-- ============================================================

create table informe (
  id              bigint generated always as identity primary key,
  plantilla_id    smallint not null references plantilla_informe(id),
  autor_id        uuid not null references usuario(id),
  periodo_inicio  date not null,
  periodo_fin     date not null,
  estado          estado_informe not null default 'borrador',
  creado_en       timestamptz not null default now(),
  actualizado_en  timestamptz not null default now(),
  check (periodo_fin >= periodo_inicio)
);

create table version_informe (
  id                    bigint generated always as identity primary key,
  informe_id            bigint not null references informe(id) on delete cascade,
  numero                integer not null,
  filtros               jsonb not null default '{}'::jsonb,
  agrupacion            text,
  tabla                 jsonb not null default '[]'::jsonb,
  resumen               text,
  resumen_generado_por  text,  -- p. ej. 'qwen3:8b'
  creado_por            uuid references usuario(id),
  creado_en             timestamptz not null default now(),
  unique (informe_id, numero)
);

create table cambio (
  id                    bigint generated always as identity primary key,
  informe_id            bigint not null references informe(id) on delete cascade,
  version_origen_id     bigint not null references version_informe(id),
  version_resultado_id  bigint references version_informe(id),
  usuario_id            uuid not null references usuario(id),
  peticion              text not null,
  tipo                  tipo_cambio not null,
  estado                estado_cambio not null default 'propuesto',
  creado_en             timestamptz not null default now(),
  resuelto_en           timestamptz
);

create table exportacion (
  archivo_id   bigint primary key references archivo(id) on delete cascade,
  version_id   bigint not null references version_informe(id) on delete restrict,
  formato      formato_export not null,
  version_git  text,
  creado_por   uuid references usuario(id),
  creado_en    timestamptz not null default now()
);

-- ============================================================
-- 7. LOTES, REVISIÓN Y ENVÍO
-- ============================================================

create table lote_revision (
  id           bigint generated always as identity primary key,
  codigo       text not null unique check (codigo ~ '^L-\d{4}-\d{3}$'),
  redactor_id  uuid not null references usuario(id),
  revisor_id   uuid not null references usuario(id),
  estado       estado_lote not null default 'abierto',
  creado_en    timestamptz not null default now(),
  cerrado_en   timestamptz,
  check (redactor_id <> revisor_id)
);

create table incluye (
  lote_id       bigint not null references lote_revision(id) on delete cascade,
  archivo_id    bigint not null references archivo(id) on delete restrict,
  decision      decision_archivo not null default 'pendiente',
  comentario    text,
  decidido_por  uuid references usuario(id),
  decidido_en   timestamptz,
  primary key (lote_id, archivo_id),
  check (decision <> 'retornado' or (comentario is not null and length(btrim(comentario)) > 0))
);

create table envio (
  id              bigint generated always as identity primary key,
  lote_id         bigint not null references lote_revision(id) on delete restrict,
  destinatario_id bigint not null references destinatario(id) on delete restrict,
  fecha           timestamptz not null default now(),
  estado          estado_envio not null default 'preparado',
  canal           text not null default 'email',
  creado_por      uuid references usuario(id),
  unique (id, lote_id)
);

create table envio_archivo (
  envio_id    bigint not null,
  archivo_id  bigint not null,
  lote_id     bigint not null,
  primary key (envio_id, archivo_id),
  foreign key (envio_id, lote_id) references envio(id, lote_id) on delete cascade,
  foreign key (lote_id, archivo_id) references incluye(lote_id, archivo_id) on delete restrict
);

-- ============================================================
-- 8. FILTROS, MENSAJERÍA Y AUDITORÍA
-- ============================================================

create table filtro_guardado (
  id           bigint generated always as identity primary key,
  usuario_id   uuid not null references usuario(id) on delete cascade,
  plantilla_id smallint references plantilla_informe(id) on delete set null,
  nombre       text not null,
  criterios    jsonb not null default '{}'::jsonb,
  creado_en    timestamptz not null default now(),
  unique (usuario_id, nombre)
);

create table mensaje (
  id            bigint generated always as identity primary key,
  remitente_id  uuid not null references usuario(id),
  informe_id    bigint references informe(id) on delete set null,
  lote_id       bigint references lote_revision(id) on delete set null,
  asunto        text,
  cuerpo        text not null,
  creado_en     timestamptz not null default now()
);

create table mensaje_receptor (
  mensaje_id  bigint not null references mensaje(id) on delete cascade,
  usuario_id  uuid not null references usuario(id) on delete cascade,
  leido_en    timestamptz,
  primary key (mensaje_id, usuario_id)
);

-- Sustituye a las cinco tablas GESTIONA_* del E-R v0.5.
create table auditoria (
  id          bigint generated always as identity primary key,
  actor_id    uuid references usuario(id),
  entidad     text not null,
  entidad_id  text,
  accion      text not null,
  datos       jsonb,
  creado_en   timestamptz not null default now()
);

create index ix_auditoria_entidad on auditoria (entidad, entidad_id);
create index ix_auditoria_fecha   on auditoria (creado_en);

-- ============================================================
-- 9. DATOS DEL CAT
-- ============================================================

create table consorciado (
  id               bigint generated always as identity primary key,
  comarca_id       smallint not null references comarca(id),
  nombre           text not null,
  tipo             tipo_consorciado not null,
  poblacion        integer check (poblacion >= 0),
  dotacion_m3_anio numeric(12,2) check (dotacion_m3_anio >= 0),
  fecha_alta       date,
  activo           boolean not null default true,
  unique (nombre, tipo)
);

create table punto_entrega (
  id             bigint generated always as identity primary key,
  consorciado_id bigint not null references consorciado(id) on delete cascade,
  nombre         text not null,
  deposito       text,
  lat            numeric(9,6) check (lat between -90 and 90),
  lon            numeric(9,6) check (lon between -180 and 180),
  activo         boolean not null default true,
  unique (consorciado_id, nombre)
);

create table suministro (
  punto_id         bigint not null references punto_entrega(id) on delete cascade,
  periodo          date not null,
  volumen_m3       numeric(14,2) not null check (volumen_m3 >= 0),
  caudal_medio_m3s numeric(10,4) check (caudal_medio_m3s >= 0),
  primary key (punto_id, periodo),
  check (extract(day from periodo) = 1)
);

create table parametro_calidad (
  id           smallint generated always as identity primary key,
  nombre       text not null unique,
  unidad       text,
  limite_legal numeric(12,4),  -- valor máximo
  limite_min   numeric(12,4),  -- valor mínimo, si aplica
  referencia   text            -- RD 3/2023, etc.
);

create table analitica (
  id            bigint generated always as identity primary key,
  punto_id      bigint not null references punto_entrega(id) on delete cascade,
  parametro_id  smallint not null references parametro_calidad(id),
  fecha         timestamptz not null,
  valor         numeric(12,4) not null,
  cumple        boolean,
  laboratorio   text
);

create index ix_analitica_punto_fecha on analitica (punto_id, fecha);
create index ix_analitica_parametro   on analitica (parametro_id, fecha);

create table facturacion (
  periodo          date not null,
  consorciado_id   bigint not null references consorciado(id) on delete cascade,
  m3_facturados    numeric(14,2) not null check (m3_facturados >= 0),
  tarifa_eur_m3    numeric(10,4) not null check (tarifa_eur_m3 >= 0),
  importe_eur      numeric(14,2) generated always as (round(m3_facturados * tarifa_eur_m3, 2)) stored,
  primary key (periodo, consorciado_id),
  check (extract(day from periodo) = 1)
);

create table instalacion (
  id          smallint generated always as identity primary key,
  nombre      text not null unique,
  tipo        tipo_instalacion not null,
  comarca_id  smallint references comarca(id)
);

create table consumo_energia (
  periodo        date not null,
  instalacion_id smallint not null references instalacion(id) on delete cascade,
  kwh            numeric(14,2) not null check (kwh >= 0),
  primary key (periodo, instalacion_id),
  check (extract(day from periodo) = 1)
);

create table proyecto_inversion (
  id              bigint generated always as identity primary key,
  comarca_id      smallint not null references comarca(id),
  nombre          text not null,
  presupuesto_eur numeric(14,2) check (presupuesto_eur >= 0),
  ejecutado_eur   numeric(14,2) check (ejecutado_eur >= 0),
  avance_pct      numeric(5,2) check (avance_pct between 0 and 100),
  estado          text
);

-- ============================================================
-- 10. FUNCIONES Y DISPARADORES
-- ============================================================

create or replace function set_actualizado_en()
returns trigger
language plpgsql
as $$
begin
  new.actualizado_en := now();
  return new;
end;
$$;

create trigger trg_usuario_actualizado
  before update on usuario
  for each row execute function set_actualizado_en();

create trigger trg_informe_actualizado
  before update on informe
  for each row execute function set_actualizado_en();

-- El redactor debe tener rol redactor y el revisor, rol revisor.
create or replace function validar_lote()
returns trigger
language plpgsql
as $$
begin
  if not exists (
    select 1 from usuario_rol
    where usuario_id = new.redactor_id and rol = 'redactor'
  ) then
    raise exception 'El usuario % no tiene rol de redactor', new.redactor_id;
  end if;

  if not exists (
    select 1 from usuario_rol
    where usuario_id = new.revisor_id and rol = 'revisor'
  ) then
    raise exception 'El usuario % no tiene rol de revisor', new.revisor_id;
  end if;

  return new;
end;
$$;

create trigger trg_lote_roles
  before insert or update on lote_revision
  for each row execute function validar_lote();

-- Un archivo solo puede estar en un lote activo a la vez.
create or replace function validar_archivo_en_lote()
returns trigger
language plpgsql
as $$
begin
  if exists (
    select 1
    from incluye i
    join lote_revision l on l.id = i.lote_id
    where i.archivo_id = new.archivo_id
      and i.lote_id <> new.lote_id
      and l.estado in ('abierto', 'en_revision', 'cerrado')
  ) then
    raise exception 'El archivo % ya pertenece a otro lote activo', new.archivo_id;
  end if;

  return new;
end;
$$;

create trigger trg_incluye_unico
  before insert on incluye
  for each row execute function validar_archivo_en_lote();

-- Al cambiar la decisión se registra quién y cuándo.
create or replace function registrar_decision()
returns trigger
language plpgsql
as $$
begin
  if new.decision is distinct from old.decision then
    new.decidido_en := now();
    if new.decision = 'retornado'
       and (new.comentario is null or length(btrim(new.comentario)) = 0) then
      raise exception 'Retornar exige un comentario';
    end if;
  end if;

  return new;
end;
$$;

create trigger trg_incluye_decision
  before update on incluye
  for each row execute function registrar_decision();

-- Un archivo ya enviado no puede cambiar de decisión.
create or replace function bloquear_decision_enviada()
returns trigger
language plpgsql
as $$
begin
  if exists (
    select 1 from envio_archivo
    where archivo_id = new.archivo_id and lote_id = new.lote_id
  ) then
    raise exception 'El archivo % ya fue enviado; su decisión no puede cambiar', new.archivo_id;
  end if;

  return new;
end;
$$;

create trigger trg_incluye_inmutable
  before update on incluye
  for each row execute function bloquear_decision_enviada();

-- Solo se envían archivos aprobados del lote del envío.
create or replace function validar_envio_archivo()
returns trigger
language plpgsql
as $$
declare
  v_decision decision_archivo;
begin
  select decision into v_decision
  from incluye
  where lote_id = new.lote_id and archivo_id = new.archivo_id;

  if v_decision is null then
    raise exception 'El archivo % no pertenece al lote %', new.archivo_id, new.lote_id;
  end if;

  if v_decision <> 'aprobado' then
    raise exception 'Solo se envían archivos aprobados (archivo %, decisión %)',
      new.archivo_id, v_decision;
  end if;

  return new;
end;
$$;

create trigger trg_envio_archivo_aprobado
  before insert on envio_archivo
  for each row execute function validar_envio_archivo();

-- Numera las versiones de un informe de forma consecutiva.
create or replace function asignar_numero_version()
returns trigger
language plpgsql
as $$
begin
  if new.numero is null then
    select coalesce(max(numero), 0) + 1
      into new.numero
    from version_informe
    where informe_id = new.informe_id;
  end if;

  return new;
end;
$$;

create trigger trg_version_numero
  before insert on version_informe
  for each row execute function asignar_numero_version();

-- Las versiones de un cambio deben pertenecer al mismo informe.
create or replace function validar_cambio()
returns trigger
language plpgsql
as $$
declare
  v_informe bigint;
begin
  select informe_id into v_informe
  from version_informe where id = new.version_origen_id;

  if v_informe is distinct from new.informe_id then
    raise exception 'La versión de origen no pertenece al informe %', new.informe_id;
  end if;

  if new.version_resultado_id is not null then
    select informe_id into v_informe
    from version_informe where id = new.version_resultado_id;

    if v_informe is distinct from new.informe_id then
      raise exception 'La versión de resultado no pertenece al informe %', new.informe_id;
    end if;
  end if;

  return new;
end;
$$;

create trigger trg_cambio_versiones
  before insert or update on cambio
  for each row execute function validar_cambio();

-- Calcula el cumplimiento de una analítica según los límites del parámetro.
create or replace function calcular_cumple()
returns trigger
language plpgsql
as $$
declare
  p parametro_calidad%rowtype;
begin
  select * into p from parametro_calidad where id = new.parametro_id;

  if p.limite_legal is null and p.limite_min is null then
    new.cumple := null;
  else
    new.cumple :=
      (p.limite_min is null or new.valor >= p.limite_min)
      and
      (p.limite_legal is null or new.valor <= p.limite_legal);
  end if;

  return new;
end;
$$;

create trigger trg_analitica_cumple
  before insert or update of valor, parametro_id on analitica
  for each row execute function calcular_cumple();

-- ============================================================
-- 11. VISTAS DE APOYO
-- ============================================================

create or replace view v_consumo_periodo as
select s.periodo,
       co.nombre as comarca,
       c.nombre  as consorciado,
       c.tipo,
       sum(s.volumen_m3) as volumen_m3
from suministro s
join punto_entrega pe on pe.id = s.punto_id
join consorciado c    on c.id = pe.consorciado_id
join comarca co       on co.id = c.comarca_id
group by s.periodo, co.nombre, c.nombre, c.tipo;

create or replace view v_cumplimiento_calidad as
select date_trunc('month', a.fecha)::date as periodo,
       pc.nombre as parametro,
       count(*) as analiticas,
       count(*) filter (where a.cumple) as cumplen,
       round(100.0 * count(*) filter (where a.cumple) / nullif(count(*), 0), 2) as pct_cumplimiento
from analitica a
join parametro_calidad pc on pc.id = a.parametro_id
group by 1, 2;

create or replace view v_archivos_pendientes as
select a.id, a.nombre_archivo, a.periodo, a.estado_clasificacion, a.requiere_revision
from archivo a
where a.estado_clasificacion in ('pendiente', 'revisar', 'sin_clasificar');

-- ============================================================
-- 12. SEGURIDAD (RLS) · Supabase o Postgres puro
-- ============================================================
--
-- Funciona igual en Supabase y en Postgres puro:
--   · Supabase / PostgREST rellena request.jwt.claim.sub
--   · En local o en tests se usa app.usuario_id
--     (set local app.usuario_id = '<uuid>';)

create or replace function usuario_actual()
returns uuid
language sql
stable
as $$
  select coalesce(
    nullif(current_setting('request.jwt.claim.sub', true), ''),
    nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub',
    nullif(current_setting('app.usuario_id', true), '')
  )::uuid;
$$;

create or replace function tiene_rol(p_rol rol_usuario)
returns boolean
language sql
stable
security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from usuario_rol
    where usuario_id = usuario_actual() and rol = p_rol
  );
$$;

create or replace function puede_ver_archivo(p_archivo bigint)
returns boolean
language sql
stable
security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from archivo a
    join carpeta c on c.id = a.carpeta_id
    where a.id = p_archivo and c.usuario_id = usuario_actual()
  )
  or exists (
    select 1
    from incluye i
    join lote_revision l on l.id = i.lote_id
    where i.archivo_id = p_archivo
      and (l.redactor_id = usuario_actual() or l.revisor_id = usuario_actual())
  )
  or tiene_rol('admin');
$$;

-- --- Funciones auxiliares de RLS ----------------------------------------
-- Son security definer: consultan las tablas sin volver a aplicar RLS. Eso
-- evita la recursión entre políticas (informe <-> version_informe) y es más
-- rápido que repetir la misma subconsulta en cada política.

create or replace function es_redactor_de(p_lote bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1 from lote_revision
    where id = p_lote and redactor_id = usuario_actual()
  );
$$;

create or replace function es_revisor_de(p_lote bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1 from lote_revision
    where id = p_lote and revisor_id = usuario_actual()
  );
$$;

create or replace function participa_en_lote(p_lote bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1 from lote_revision
    where id = p_lote
      and (redactor_id = usuario_actual() or revisor_id = usuario_actual())
  );
$$;

create or replace function es_propietario_de_archivo(p_archivo bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from archivo a
    join carpeta c on c.id = a.carpeta_id
    where a.id = p_archivo and c.usuario_id = usuario_actual()
  );
$$;

create or replace function es_autor_de_informe(p_informe bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1 from informe
    where id = p_informe and autor_id = usuario_actual()
  );
$$;

-- Un revisor ve el informe si alguna de sus exportaciones está en un lote
-- que él revisa.
create or replace function es_revisor_de_informe(p_informe bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from lote_revision l
    join incluye i          on i.lote_id = l.id
    join exportacion e      on e.archivo_id = i.archivo_id
    join version_informe v  on v.id = e.version_id
    where v.informe_id = p_informe
      and l.revisor_id = usuario_actual()
  );
$$;

create or replace function puede_ver_informe(p_informe bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select es_autor_de_informe(p_informe)
      or es_revisor_de_informe(p_informe)
      or tiene_rol('admin');
$$;

create or replace function es_autor_de_version(p_version bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from version_informe v
    join informe i on i.id = v.informe_id
    where v.id = p_version and i.autor_id = usuario_actual()
  );
$$;

create or replace function participa_en_envio(p_envio bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1
    from envio e
    join lote_revision l on l.id = e.lote_id
    where e.id = p_envio
      and (l.redactor_id = usuario_actual() or l.revisor_id = usuario_actual())
  );
$$;

create or replace function puede_ver_mensaje(p_mensaje bigint)
returns boolean language sql stable security definer
set search_path = cat, public
as $$
  select exists (
    select 1 from mensaje_receptor
    where mensaje_id = p_mensaje and usuario_id = usuario_actual()
  );
$$;

alter table usuario            enable row level security;
alter table usuario_rol        enable row level security;
alter table carpeta            enable row level security;
alter table archivo            enable row level security;
alter table informe            enable row level security;
alter table version_informe    enable row level security;
alter table cambio             enable row level security;
alter table exportacion        enable row level security;
alter table lote_revision      enable row level security;
alter table incluye            enable row level security;
alter table envio              enable row level security;
alter table envio_archivo      enable row level security;
alter table destinatario       enable row level security;
alter table filtro_guardado    enable row level security;
alter table mensaje            enable row level security;
alter table mensaje_receptor   enable row level security;
alter table auditoria          enable row level security;

create policy usuario_propio on usuario
  for select to authenticated
  using (id = usuario_actual() or tiene_rol('admin'));

create policy usuario_admin on usuario
  for all to authenticated
  using (tiene_rol('admin'))
  with check (tiene_rol('admin'));

create policy carpeta_propia on carpeta
  for all to authenticated
  using (usuario_id = usuario_actual() or tiene_rol('admin'))
  with check (usuario_id = usuario_actual() or tiene_rol('admin'));

create policy archivo_lectura on archivo
  for select to authenticated
  using (puede_ver_archivo(id));

-- Aquí no se puede usar es_propietario_de_archivo(): en un INSERT la fila
-- todavía no existe y la función devolvería false. Se comprueba la carpeta.
create policy archivo_escritura on archivo
  for all to authenticated
  using (
    exists (
      select 1 from carpeta c
      where c.id = archivo.carpeta_id and c.usuario_id = usuario_actual()
    )
    or tiene_rol('admin')
  )
  with check (
    exists (
      select 1 from carpeta c
      where c.id = archivo.carpeta_id and c.usuario_id = usuario_actual()
    )
    or tiene_rol('admin')
  );

create policy lote_participantes on lote_revision
  for select to authenticated
  using (
    redactor_id = usuario_actual()
    or revisor_id = usuario_actual()
    or tiene_rol('admin')
  );

-- El redactor abre el lote y designa revisor; el revisor lo cierra.
-- El control de qué columnas puede tocar cada uno se hace en la API.
create policy lote_alta on lote_revision
  for insert to authenticated
  with check (redactor_id = usuario_actual() or tiene_rol('admin'));

create policy lote_actualiza on lote_revision
  for update to authenticated
  using (
    redactor_id = usuario_actual()
    or revisor_id = usuario_actual()
    or tiene_rol('admin')
  )
  with check (
    redactor_id = usuario_actual()
    or revisor_id = usuario_actual()
    or tiene_rol('admin')
  );

create policy envio_participantes on envio
  for select to authenticated
  using (participa_en_envio(id) or tiene_rol('admin'));

-- Solo el revisor del lote (o un administrador) lanza el envío.
create policy envio_alta on envio
  for insert to authenticated
  with check (es_revisor_de(lote_id) or tiene_rol('admin'));

create policy envio_actualiza on envio
  for update to authenticated
  using (es_revisor_de(lote_id) or tiene_rol('admin'))
  with check (es_revisor_de(lote_id) or tiene_rol('admin'));

-- --- Políticas del resto de tablas con RLS -------------------------------
-- Sin política, una tabla con RLS activado queda cerrada para todo el mundo.

create policy usuario_rol_propio on usuario_rol
  for select to authenticated
  using (usuario_id = usuario_actual() or tiene_rol('admin'));

create policy usuario_rol_admin on usuario_rol
  for all to authenticated
  using (tiene_rol('admin'))
  with check (tiene_rol('admin'));

create policy informe_autor on informe
  for all to authenticated
  using (autor_id = usuario_actual() or tiene_rol('admin'))
  with check (autor_id = usuario_actual() or tiene_rol('admin'));

-- Un revisor también debe poder leer el informe que revisa.
create policy informe_revisor on informe
  for select to authenticated
  using (es_revisor_de_informe(id));

create policy version_informe_lectura on version_informe
  for select to authenticated
  using (puede_ver_informe(informe_id));

create policy version_informe_escritura on version_informe
  for all to authenticated
  using (es_autor_de_informe(informe_id))
  with check (es_autor_de_informe(informe_id));

create policy cambio_autor on cambio
  for all to authenticated
  using (puede_ver_informe(informe_id))
  with check (es_autor_de_informe(informe_id));

create policy exportacion_lectura on exportacion
  for select to authenticated
  using (puede_ver_archivo(archivo_id) or tiene_rol('admin'));

create policy exportacion_escritura on exportacion
  for all to authenticated
  using (es_autor_de_version(version_id))
  with check (es_autor_de_version(version_id));

-- El revisor decide; el redactor solo consulta.
create policy incluye_lectura on incluye
  for select to authenticated
  using (participa_en_lote(lote_id) or tiene_rol('admin'));

create policy incluye_revisor on incluye
  for update to authenticated
  using (es_revisor_de(lote_id))
  with check (es_revisor_de(lote_id));

create policy incluye_redactor_alta on incluye
  for insert to authenticated
  with check (es_redactor_de(lote_id));

create policy envio_archivo_lectura on envio_archivo
  for select to authenticated
  using (participa_en_envio(envio_id) or tiene_rol('admin'));

create policy envio_archivo_alta on envio_archivo
  for insert to authenticated
  with check (participa_en_envio(envio_id) or tiene_rol('admin'));

-- Catálogo compartido: todos leen, solo el administrador mantiene.
create policy destinatario_lectura on destinatario
  for select to authenticated using (true);

create policy destinatario_admin on destinatario
  for all to authenticated
  using (tiene_rol('admin'))
  with check (tiene_rol('admin'));

create policy filtro_propio on filtro_guardado
  for all to authenticated
  using (usuario_id = usuario_actual() or tiene_rol('admin'))
  with check (usuario_id = usuario_actual() or tiene_rol('admin'));

create policy mensaje_participantes on mensaje
  for select to authenticated
  using (
    remitente_id = usuario_actual()
    or tiene_rol('admin')
    or puede_ver_mensaje(id)
  );

create policy mensaje_remitente_alta on mensaje
  for insert to authenticated
  with check (remitente_id = usuario_actual() or tiene_rol('admin'));

create policy mensaje_receptor_propio on mensaje_receptor
  for select to authenticated
  using (usuario_id = usuario_actual() or tiene_rol('admin'));

create policy mensaje_receptor_marca_leido on mensaje_receptor
  for update to authenticated
  using (usuario_id = usuario_actual())
  with check (usuario_id = usuario_actual());

-- La auditoría solo la consulta el administrador.
create policy auditoria_admin on auditoria
  for select to authenticated
  using (tiene_rol('admin'));

-- Un usuario puede ver sus propias acciones sin ser administrador.
create policy auditoria_propia on auditoria
  for select to authenticated
  using (actor_id = usuario_actual());

-- Las tablas de datos del CAT son de lectura para usuarios autenticados
-- y de escritura solo para el service role / ETL.
alter table consorciado        enable row level security;
alter table punto_entrega      enable row level security;
alter table suministro         enable row level security;
alter table parametro_calidad  enable row level security;
alter table analitica          enable row level security;
alter table facturacion        enable row level security;
alter table instalacion        enable row level security;
alter table consumo_energia    enable row level security;
alter table proyecto_inversion enable row level security;

create policy datos_lectura on consorciado
  for select to authenticated using (true);
create policy datos_lectura on punto_entrega
  for select to authenticated using (true);
create policy datos_lectura on suministro
  for select to authenticated using (true);
create policy datos_lectura on parametro_calidad
  for select to authenticated using (true);
create policy datos_lectura on analitica
  for select to authenticated using (true);
create policy datos_lectura on facturacion
  for select to authenticated using (true);
create policy datos_lectura on instalacion
  for select to authenticated using (true);
create policy datos_lectura on consumo_energia
  for select to authenticated using (true);
create policy datos_lectura on proyecto_inversion
  for select to authenticated using (true);

-- ============================================================
-- 13. CATÁLOGOS INICIALES
-- ============================================================

insert into departamento (codigo, nombre) values
  ('explotacio', 'Explotació'),
  ('qualitat',   'Qualitat'),
  ('economic',   'Econòmic'),
  ('energia',    'Energia'),
  ('obres',      'Obres'),
  ('direccio',   'Direcció'),
  ('sistemes',   'Sistemes');

insert into comarca (codigo, nombre) values
  ('tarragones',    'Tarragonès'),
  ('baix-camp',     'Baix Camp'),
  ('alt-camp',      'Alt Camp'),
  ('baix-penedes',  'Baix Penedès'),
  ('conca-barbera', 'Conca de Barberà'),
  ('priorat',       'Priorat'),
  ('baix-ebre',     'Baix Ebre');

insert into plantilla_informe (departamento_id, codigo, nombre, periodicidad, secciones)
select d.id, v.codigo, v.nombre, v.periodicidad, v.secciones::jsonb
from (values
  ('explotacio', 'subministrament', 'Subministrament mensual', 'mensual',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Taula"},{"orden":3,"titulo":"Gráfic"},{"orden":4,"titulo":"Incidents"}]'),
  ('explotacio', 'sequera', 'Informe de sequera', 'trimestral',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Reserves"},{"orden":3,"titulo":"Consums"},{"orden":4,"titulo":"Mesures"}]'),
  ('direccio',   'memoria-anual', 'Memòria anual', 'anual',
   '[{"orden":1,"titulo":"Resum executiu"},{"orden":2,"titulo":"KPIs"},{"orden":3,"titulo":"Explotació"},{"orden":4,"titulo":"Qualitat"},{"orden":5,"titulo":"Facturació"},{"orden":6,"titulo":"Energia"},{"orden":7,"titulo":"Inversions"},{"orden":8,"titulo":"Actuacions"},{"orden":9,"titulo":"Annexos"}]'),
  ('qualitat',   'qualitat-aigua', 'Qualitat de l''aigua', 'mensual',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Paràmetres"},{"orden":3,"titulo":"Incidents"}]'),
  ('economic',   'facturacio', 'Facturació', 'trimestral',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Detall"},{"orden":3,"titulo":"Desviacions"}]'),
  ('energia',    'consum-energia', 'Consum d''energia', 'mensual',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Detall"}]'),
  ('economic',   'inversions', 'Inversions', 'trimestral',
   '[{"orden":1,"titulo":"Resum"},{"orden":2,"titulo":"Obres en curs"},{"orden":3,"titulo":"Desviacions"}]')
) as v(dep_codigo, codigo, nombre, periodicidad, secciones)
join departamento d on d.codigo = v.dep_codigo;

-- ============================================================
-- 14. OPCIONAL · BÚSQUEDA SEMÁNTICA (fase 2)
-- ============================================================
--
-- create table archivo_embedding (
--   archivo_id bigint primary key references archivo(id) on delete cascade,
--   modelo     text not null,
--   embedding  vector(1024) not null,
--   creado_en  timestamptz not null default now()
-- );
--
-- create index ix_archivo_embedding
--   on archivo_embedding using hnsw (embedding vector_cosine_ops);
