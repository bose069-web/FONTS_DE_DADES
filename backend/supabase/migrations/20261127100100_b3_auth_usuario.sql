-- B3 · auth.users → cat.usuario
-- Autor: Boubacar Seck · 27/11/2026
--
-- Sin esta fila en cat.usuario, usuario_actual() no encuentra a nadie y RLS
-- deja fuera a todo el mundo. Al darse de alta en Supabase Auth se crea el
-- usuario; los roles los pone después el admin (no se dan roles solos).
--
-- Metadatos opcionales al invitar (raw_user_meta_data):
--   { "nombre": "Núria Valls", "departamento": "explotacio", "idioma": "ca" }

create or replace function cat.alta_usuario_desde_auth()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_nombre text;
  v_dep    smallint;
  v_idioma cat.idioma;
begin
  v_nombre := coalesce(
    nullif(btrim(new.raw_user_meta_data ->> 'nombre'), ''),
    split_part(coalesce(new.email, ''), '@', 1),
    'Usuari'
  );

  select d.id into v_dep
  from cat.departamento d
  where d.codigo = new.raw_user_meta_data ->> 'departamento';

  v_idioma := case when new.raw_user_meta_data ->> 'idioma' = 'es'
                   then 'es'::cat.idioma else 'ca'::cat.idioma end;

  insert into cat.usuario (id, departamento_id, nombre, email, idioma)
  values (new.id, v_dep, v_nombre, new.email, v_idioma)
  on conflict (id) do nothing;

  return new;
end;
$$;

-- Si cambia el email en Auth, se copia.
create or replace function cat.sincronizar_email_desde_auth()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.email is distinct from old.email then
    update cat.usuario set email = new.email where id = new.id;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_auth_alta_usuario on auth.users;
create trigger trg_auth_alta_usuario
  after insert on auth.users
  for each row execute function cat.alta_usuario_desde_auth();

drop trigger if exists trg_auth_email_usuario on auth.users;
create trigger trg_auth_email_usuario
  after update of email on auth.users
  for each row execute function cat.sincronizar_email_desde_auth();

-- Al borrar en Auth se borra el usuario (lo que estaba comentado en el esquema v1.0).
alter table cat.usuario
  drop constraint if exists usuario_auth_fk,
  add constraint usuario_auth_fk foreign key (id) references auth.users(id) on delete cascade;

-- Los usuarios que ya existieran en Auth antes de la migración.
insert into cat.usuario (id, nombre, email)
select u.id, coalesce(nullif(btrim(u.raw_user_meta_data ->> 'nombre'), ''), split_part(u.email, '@', 1)), u.email
from auth.users u
where u.email is not null
on conflict (id) do nothing;

revoke execute on function cat.alta_usuario_desde_auth() from public, authenticated, anon;
revoke execute on function cat.sincronizar_email_desde_auth() from public, authenticated, anon;
