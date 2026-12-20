create or replace function public.match_healthguard_kb (
  query_embedding public.vector(384),
  match_count int default 3
)
returns table (
  id bigint,
  title text,
  category text,
  content_urdu text,
  source_url text,
  is_direct_urdu_source boolean,
  similarity float
)
language sql
stable
set search_path = pg_catalog
as $$
  select
    id, title, category, content_urdu, source_url, is_direct_urdu_source,
    1 - (embedding operator(public.<=>) query_embedding) as similarity
  from public.healthguard_kb
  order by embedding operator(public.<=>) query_embedding
  limit greatest(1, least(coalesce(match_count, 3), 50));
$$;

revoke all on function public.match_healthguard_kb(public.vector, integer)
  from public, anon, authenticated;
grant execute on function public.match_healthguard_kb(public.vector, integer)
  to service_role;
