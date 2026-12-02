-- Miyar HKG route search RPC.
-- Read-only, SECURITY INVOKER: caller remains subject to table RLS.
create index if not exists sanad_routes_full_text_trgm_idx
  on public.sanad_routes using gin (route_full_text_original gin_trgm_ops);
create index if not exists sanad_members_name_trgm_idx
  on public.sanad_members using gin (narrator_name_original gin_trgm_ops);

create or replace function public.search_hkg_routes(p_query text, p_limit integer default 20)
returns table (
  source_title text,
  source_url text,
  route_id uuid,
  hadith_record_id uuid,
  external_route_id text,
  external_hadith_id text,
  book_title text,
  author_name text,
  hadith_number text,
  page_locator text,
  route_group_id text,
  group_meaning text,
  route_matn_original text,
  route_isnad_original text,
  route_full_text_original text,
  route_grade_assertion text,
  hadith_grade_assertion text,
  narrator_names text[],
  narrator_source_ids text[],
  source_warning text
)
language sql
stable
security invoker
set search_path = public
as $$
  select
    s.title,
    s.canonical_url,
    r.id,
    h.id,
    r.external_route_id,
    h.external_id,
    h.book_title,
    h.author_name,
    h.hadith_number,
    coalesce(r.source_page, h.page_locator),
    r.source_group_id,
    g.meaning_text,
    r.route_matn_original,
    r.route_isnad_original,
    r.route_full_text_original,
    r.source_grade_assertion,
    h.source_grade_assertion,
    coalesce(n.names, array[]::text[]),
    coalesce(n.source_ids, array[]::text[]),
    coalesce(g.warning, s.limitations::text)
  from public.sanad_routes r
  join public.source_registry s on s.id = r.source_id
  left join public.hadith_records h on h.id = r.hadith_record_id
  left join public.source_groups g
    on g.source_id = r.source_id and g.external_group_id = r.source_group_id
  left join lateral (
    select
      array_agg(sm.narrator_name_original order by sm.position)
        filter (where sm.narrator_name_original is not null) as names,
      array_agg(sm.source_narrator_id order by sm.position)
        filter (where sm.source_narrator_id is not null) as source_ids
    from public.sanad_members sm
    where sm.route_id = r.id
  ) n on true
  where s.source_key = 'hkg_qataruts'
    and s.visibility = 'public'
    and r.visibility = 'public'
    and nullif(btrim(p_query), '') is not null
    and (
      coalesce(r.route_full_text_original, '') ilike '%' || btrim(p_query) || '%'
      or coalesce(h.book_title, '') ilike '%' || btrim(p_query) || '%'
      or coalesce(h.author_name, '') ilike '%' || btrim(p_query) || '%'
      or exists (
        select 1 from public.sanad_members sm
        where sm.route_id = r.id
          and coalesce(sm.narrator_name_original, '') ilike '%' || btrim(p_query) || '%'
      )
    )
  order by h.external_id, r.route_order nulls last, r.external_route_id
  limit least(greatest(coalesce(p_limit, 20), 1), 50)
$$;

revoke all on function public.search_hkg_routes(text, integer) from public;
grant execute on function public.search_hkg_routes(text, integer) to anon, authenticated;
