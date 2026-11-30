-- B1 · Permisos para que la API trabaje con RLS sobre el esquema `cat`
-- Autor: Boubacar Seck · 27/11/2026
--
-- La API se conecta como `postgres` y, en cada petición, hace
--   set local role authenticated;
--   select set_config('request.jwt.claim.sub', '<uuid del token>', true);
-- Así las políticas de Héctor se aplican igual que desde Supabase.
-- `cat` no es `public`, así que Supabase no da estos permisos solo.

grant usage on schema cat to authenticated;
grant select, insert, update, delete on all tables in schema cat to authenticated;
grant usage, select on all sequences in schema cat to authenticated;
grant execute on all functions in schema cat to authenticated;

alter default privileges in schema cat grant select, insert, update, delete on tables to authenticated;
alter default privileges in schema cat grant usage, select on sequences to authenticated;
alter default privileges in schema cat grant execute on functions to authenticated;
