-- Public, privacy-preserving character popularity summary.
-- Only character IDs and distinct owner counts are exposed; no user identifiers or profile data.
create or replace function public.get_character_popularity()
returns table(character_id text, owner_count bigint)
language sql
stable
security definer
set search_path = pg_catalog, public, private
as $function$
  with ownership as materialized (
    select distinct ud.user_id, owned.character_id
    from public.user_data as ud
    cross join lateral jsonb_array_elements_text(
      case
        when jsonb_typeof(ud.payload->'owned') = 'array' then ud.payload->'owned'
        else '[]'::jsonb
      end
    ) as owned(character_id)
    where ud.user_id is not null
  )
  select catalog.character_id, count(ownership.user_id)::bigint as owner_count
  from private.moamoa_character_catalog as catalog
  left join ownership on ownership.character_id = catalog.character_id
  where catalog.is_active
  group by catalog.character_id
  having count(ownership.user_id) > 0
  order by count(ownership.user_id) desc, catalog.character_id asc
  limit 3;
$function$;

revoke all on function public.get_character_popularity() from public;
grant execute on function public.get_character_popularity() to anon, authenticated;
