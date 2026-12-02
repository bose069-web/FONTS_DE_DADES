-- Un archivo RETORNADO sale de su lote y se puede volver a revisar en un lote nuevo
-- (opción 2, decidida con Richard el 30/11). El lote original lo sigue mostrando como «Retornat».
-- Autor: Boubacar Seck · 30/11/2026
-- ESTADO: PENDIENTE DE HÉCTOR (cambia su trigger validar_archivo_en_lote del esquema v1.0).

create or replace function cat.validar_archivo_en_lote()
returns trigger
language plpgsql
security definer
set search_path = cat, public
as $$
begin
  if exists (
    select 1
    from incluye i
    join lote_revision l on l.id = i.lote_id
    where i.archivo_id = new.archivo_id
      and i.lote_id <> new.lote_id
      and i.decision <> 'retornado'
      and l.estado in ('abierto', 'en_revision', 'cerrado')
  ) then
    raise exception 'El archivo % ya pertenece a otro lote activo', new.archivo_id;
  end if;
  return new;
end;
$$;
