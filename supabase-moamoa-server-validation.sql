-- MOAMOA server-authoritative free draw and daily attendance
-- Safe to re-run: tables, indexes, grants, migrations and functions are idempotent.
create extension if not exists pgcrypto;

create table if not exists public.moamoa_gacha_draws (
  user_id uuid primary key references auth.users(id) on delete cascade,
  character_id text check (character_id in ('tori','mongi','paenggu','nabi','ppiyak','mochi')),
  is_legacy boolean not null default false,
  drawn_at timestamptz not null default now()
);
alter table public.moamoa_gacha_draws enable row level security;
revoke all on public.moamoa_gacha_draws from anon, authenticated;
grant select on public.moamoa_gacha_draws to service_role;

create table if not exists public.moamoa_attendance (
  user_id uuid not null references auth.users(id) on delete cascade,
  attendance_date date not null,
  checked_at timestamptz not null default now(),
  primary key (user_id, attendance_date)
);
alter table public.moamoa_attendance enable row level security;
revoke all on public.moamoa_attendance from anon, authenticated;
grant select on public.moamoa_attendance to service_role;

-- Import existing synced draw state. Imported records are marked legacy.
insert into public.moamoa_gacha_draws(user_id, character_id, is_legacy, drawn_at)
select d.user_id,
  (select h.item->>'id'
   from jsonb_array_elements(
     case when jsonb_typeof(d.payload->'history')='array'
          then d.payload->'history' else '[]'::jsonb end
   ) with ordinality as h(item, ord)
   where h.item->>'id' in ('tori','mongi','paenggu','nabi','ppiyak','mochi')
   order by h.ord desc limit 1),
  true, coalesce(d.updated_at, now())
from public.user_data as d
where d.payload->>'used'='true'
on conflict (user_id) do nothing;

-- Import valid attendance dates without allowing malformed values to abort migration.
insert into public.moamoa_attendance(user_id, attendance_date)
select d.user_id,
  case when pg_input_is_valid(a.day_text, 'date')
       then a.day_text::date else null end
from public.user_data as d
cross join lateral jsonb_array_elements_text(
  case when jsonb_typeof(d.payload->'attendance')='array'
       then d.payload->'attendance' else '[]'::jsonb end
) as a(day_text)
where pg_input_is_valid(a.day_text, 'date')
on conflict (user_id, attendance_date) do nothing;

create or replace function public.draw_free_character()
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $
declare
  v_user_id uuid := auth.uid();
  v_character text;
  v_drawn_at timestamptz;
  v_characters text[] := array['tori','mongi','paenggu','nabi','ppiyak','mochi','dori','coco','mongsil','rangi','hamji','kkurung','kkungdi'];
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  v_character := v_characters[1 + floor(random() * array_length(v_characters,1))::integer];
  insert into public.moamoa_gacha_draws(user_id, character_id)
  values (v_user_id, v_character)
  on conflict (user_id) do nothing
  returning character_id, drawn_at into v_character, v_drawn_at;
  if found then
    return jsonb_build_object('ok', true, 'already_used', false,
      'character_id', v_character, 'drawn_at', v_drawn_at);
  end if;
  select character_id, drawn_at into v_character, v_drawn_at
  from public.moamoa_gacha_draws where user_id = v_user_id;
  return jsonb_build_object('ok', false, 'already_used', true,
    'character_id', v_character, 'drawn_at', v_drawn_at);
end;
$$;
revoke all on function public.draw_free_character() from public, anon;
grant execute on function public.draw_free_character() to authenticated;

create or replace function public.claim_daily_attendance()
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $
declare
  v_user_id uuid := auth.uid();
  v_date date := (now() at time zone 'Asia/Seoul')::date;
  v_checked_at timestamptz;
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  insert into public.moamoa_attendance(user_id, attendance_date)
  values (v_user_id, v_date)
  on conflict (user_id, attendance_date) do nothing
  returning checked_at into v_checked_at;
  if found then
    return jsonb_build_object('ok', true, 'already_checked', false,
      'attendance_date', v_date, 'checked_at', v_checked_at);
  end if;
  select checked_at into v_checked_at from public.moamoa_attendance
  where user_id = v_user_id and attendance_date = v_date;
  return jsonb_build_object('ok', false, 'already_checked', true,
    'attendance_date', v_date, 'checked_at', v_checked_at);
end;
$$;
revoke all on function public.claim_daily_attendance() from public, anon;
grant execute on function public.claim_daily_attendance() to authenticated;

create index if not exists moamoa_gacha_draws_drawn_at_idx
  on public.moamoa_gacha_draws(drawn_at desc);
create index if not exists moamoa_attendance_date_idx
  on public.moamoa_attendance(attendance_date desc);


-- Keep privileged table writes behind non-exposed, identity-checked helpers.
-- Public RPCs remain SECURITY INVOKER so exposed SECURITY DEFINER warnings are avoided.
create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

create or replace function private.moamoa_draw_free_character()
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid();
  v_character text;
  v_drawn_at timestamptz;
  v_characters text[] := array['tori','mongi','paenggu','nabi','ppiyak','mochi','dori','coco','mongsil','rangi','hamji','kkurung','kkungdi'];
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  v_character := v_characters[1 + floor(random() * array_length(v_characters,1))::integer];
  insert into public.moamoa_gacha_draws(user_id, character_id)
  values (v_user_id, v_character)
  on conflict (user_id) do nothing
  returning character_id, drawn_at into v_character, v_drawn_at;
  if found then
    return jsonb_build_object('ok', true, 'already_used', false,
      'character_id', v_character, 'drawn_at', v_drawn_at);
  end if;
  select character_id, drawn_at into v_character, v_drawn_at
  from public.moamoa_gacha_draws where user_id = v_user_id;
  return jsonb_build_object('ok', false, 'already_used', true,
    'character_id', v_character, 'drawn_at', v_drawn_at);
end;
$function$;

create or replace function private.moamoa_claim_daily_attendance()
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid();
  v_date date := (now() at time zone 'Asia/Seoul')::date;
  v_checked_at timestamptz;
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  insert into public.moamoa_attendance(user_id, attendance_date)
  values (v_user_id, v_date)
  on conflict (user_id, attendance_date) do nothing
  returning checked_at into v_checked_at;
  if found then
    return jsonb_build_object('ok', true, 'already_checked', false,
      'attendance_date', v_date, 'checked_at', v_checked_at);
  end if;
  select checked_at into v_checked_at from public.moamoa_attendance
  where user_id = v_user_id and attendance_date = v_date;
  return jsonb_build_object('ok', false, 'already_checked', true,
    'attendance_date', v_date, 'checked_at', v_checked_at);
end;
$function$;

revoke all on function private.moamoa_draw_free_character() from public, anon;
revoke all on function private.moamoa_claim_daily_attendance() from public, anon;
grant execute on function private.moamoa_draw_free_character() to authenticated;
grant execute on function private.moamoa_claim_daily_attendance() to authenticated;

create or replace function public.draw_free_character()
returns jsonb
language sql
security invoker
set search_path = pg_catalog, public
as $function$
  select private.moamoa_draw_free_character();
$function$;

create or replace function public.claim_daily_attendance()
returns jsonb
language sql
security invoker
set search_path = pg_catalog, public
as $function$
  select private.moamoa_claim_daily_attendance();
$function$;

revoke all on function public.draw_free_character() from public, anon;
revoke all on function public.claim_daily_attendance() from public, anon;
grant execute on function public.draw_free_character() to authenticated;
grant execute on function public.claim_daily_attendance() to authenticated;

-- Public API roles must never be able to truncate application tables.
-- Keep the intended SELECT and owner-scoped user_data grants unchanged.
REVOKE TRUNCATE ON ALL TABLES IN SCHEMA public FROM anon, authenticated;

-- Minimize public Data API grants. Only catalogue SELECT and owner-scoped user_data writes are needed.
REVOKE ALL ON TABLE
  public.admin_accounts,
  public.admin_error_logs,
  public.admin_security_events,
  public.member_activity_logs,
  public.moamoa_attendance,
  public.moamoa_gacha_draws,
  public.moamoa_orders
FROM anon, authenticated;
REVOKE ALL ON TABLE public.announcements, public.moamoa_products, public.user_data
FROM anon, authenticated;
GRANT SELECT ON TABLE public.announcements, public.moamoa_products TO anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON TABLE public.user_data TO authenticated;

-- Future objects created by the project migration owner must not inherit
-- broad Data API permissions. Required access is granted explicitly per migration.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
  REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
  REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;
-- The project's SQL role cannot modify Supabase's internal supabase_admin defaults.
-- Review any future objects created by that internal role before exposing them.


-- Animal-specific free gacha. A user still has one free draw total across all modes.
create or replace function private.moamoa_draw_free_character_for_animal(p_animal text)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare v_user_id uuid := auth.uid(); v_character text; v_drawn_at timestamptz; v_characters text[];
begin
 if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
 v_characters := case p_animal
 when '토끼' then array['tori'] when '곰' then array['mongi'] when '펭귄' then array['paenggu']
 when '고양이' then array['nabi','kkurung','kkungdi'] when '판다' then array['ppiyak']
 when '코알라' then array['mochi'] when '다람쥐' then array['dori'] when '강아지' then array['coco']
 when '양' then array['mongsil'] when '호랑이' then array['rangi'] when '햄스터' then array['hamji'] else null end;
 if v_characters is null or cardinality(v_characters)=0 then raise exception '선택할 수 없는 동물 도감입니다.' using errcode='22023'; end if;
 v_character:=v_characters[1+floor(random()*cardinality(v_characters))::integer];
 insert into public.moamoa_gacha_draws(user_id,character_id) values(v_user_id,v_character)
 on conflict(user_id) do nothing returning character_id,drawn_at into v_character,v_drawn_at;
 if found then return jsonb_build_object('ok',true,'already_used',false,'character_id',v_character,'drawn_at',v_drawn_at); end if;
 select character_id,drawn_at into v_character,v_drawn_at from public.moamoa_gacha_draws where user_id=v_user_id;
 return jsonb_build_object('ok',false,'already_used',true,'character_id',v_character,'drawn_at',v_drawn_at);
end;
$function$;
revoke all on function private.moamoa_draw_free_character_for_animal(text) from public,anon;
grant execute on function private.moamoa_draw_free_character_for_animal(text) to authenticated;
create or replace function public.draw_free_character_for_animal(p_animal text)
returns jsonb language sql security invoker set search_path=pg_catalog,public
as $function$ select private.moamoa_draw_free_character_for_animal(p_animal); $function$;
revoke all on function public.draw_free_character_for_animal(text) from public,anon;
grant execute on function public.draw_free_character_for_animal(text) to authenticated;
notify pgrst,'reload schema';
