-- Apply after schema.sql and match_function.sql, including on an existing project.
-- All application and indexing access is through the trusted service_role key.
alter table public.healthguard_kb enable row level security;
revoke all on table public.healthguard_kb from public, anon, authenticated;
grant select, insert, update, delete on table public.healthguard_kb to service_role;

revoke all on sequence public.healthguard_kb_id_seq from public, anon, authenticated;
grant usage, select, update on sequence public.healthguard_kb_id_seq to service_role;

alter function public.match_healthguard_kb(public.vector, integer)
  set search_path = pg_catalog;
revoke all on function public.match_healthguard_kb(public.vector, integer)
  from public, anon, authenticated;
grant execute on function public.match_healthguard_kb(public.vector, integer)
  to service_role;

do $$
declare
  found_schema text;
begin
  for found_schema in
    select n.nspname
    from pg_catalog.pg_proc as p
    join pg_catalog.pg_namespace as n on n.oid = p.pronamespace
    where p.proname = 'rls_auto_enable'
      and p.pronargs = 0
  loop
    execute format(
      'revoke all on function %I.rls_auto_enable() from public, anon, authenticated',
      found_schema
    );
  end loop;
end
$$;
