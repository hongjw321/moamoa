-- MOAMOA server-authoritative free draw and daily attendance
-- Safe to re-run: tables, indexes, grants, migrations and functions are idempotent.
create extension if not exists pgcrypto;

create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

-- The private catalog is the single source of truth for eligible gacha characters.
create table if not exists private.moamoa_character_catalog (
  character_id text primary key,
  animal_group text not null check (char_length(btrim(animal_group)) between 1 and 40),
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);
alter table private.moamoa_character_catalog
  drop constraint if exists moamoa_character_catalog_animal_group_check;
alter table private.moamoa_character_catalog
  add constraint moamoa_character_catalog_animal_group_check
  check (char_length(btrim(animal_group)) between 1 and 40);
alter table private.moamoa_character_catalog enable row level security;
revoke all on table private.moamoa_character_catalog from public, anon, authenticated;

insert into private.moamoa_character_catalog(character_id, animal_group) values
  ('tori','토끼'),('mongi','곰'),('paenggu','펭귄'),('nabi','고양이'),
  ('ppiyak','판다'),('mochi','코알라'),('dori','다람쥐'),('coco','강아지'),
  ('mongsil','양'),('rangi','호랑이'),('hamji','햄스터'),
  ('kkurung','고양이'),('kkungdi','고양이')
on conflict (character_id) do update set animal_group=excluded.animal_group;

create table if not exists public.moamoa_gacha_draws (
  user_id uuid primary key references auth.users(id) on delete cascade,
  character_id text,
  is_legacy boolean not null default false,
  drawn_at timestamptz not null default now()
);
alter table public.moamoa_gacha_draws enable row level security;
alter table public.moamoa_gacha_draws drop constraint if exists moamoa_gacha_draws_character_id_check;
do $constraint$
begin
  if not exists (select 1 from pg_constraint where conname='moamoa_gacha_draws_character_id_fkey') then
    alter table public.moamoa_gacha_draws
      add constraint moamoa_gacha_draws_character_id_fkey
      foreign key (character_id) references private.moamoa_character_catalog(character_id);
  end if;
end;
$constraint$;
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
   where h.item->>'id' in ('tori','mongi','paenggu','nabi','ppiyak','mochi','dori','coco','mongsil','rangi','hamji','kkurung','kkungdi')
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
  v_characters text[];
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  select array_agg(character_id order by character_id) into v_characters
  from private.moamoa_character_catalog where is_active;
  if coalesce(cardinality(v_characters),0)=0 then
    raise exception '현재 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000';
  end if;
  v_character := v_characters[1 + floor(random() * cardinality(v_characters))::integer];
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
  v_characters text[];
begin
  if v_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  select array_agg(character_id order by character_id) into v_characters
  from private.moamoa_character_catalog where is_active;
  if coalesce(cardinality(v_characters),0)=0 then
    raise exception '현재 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000';
  end if;
  v_character := v_characters[1 + floor(random() * cardinality(v_characters))::integer];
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
 if p_animal is null or char_length(btrim(p_animal)) < 1 or char_length(p_animal) > 40 then
   raise exception '선택할 수 없는 동물 도감입니다.' using errcode='22023';
 end if;
 select array_agg(character_id order by character_id) into v_characters
 from private.moamoa_character_catalog where is_active and animal_group=p_animal;
 if coalesce(cardinality(v_characters),0)=0 then
   raise exception '선택한 동물 도감에 현재 뽑을 수 있는 친구가 없습니다.' using errcode='22023';
 end if;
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

-- Sync the active gacha pool from the administrator-managed homepage character list.
create or replace function public.sync_moamoa_character_catalog(p_characters jsonb)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $function$
declare
  v_record jsonb;
  v_id text;
  v_animal text;
  v_count integer := 0;
begin
  if jsonb_typeof(p_characters) <> 'array'
     or jsonb_array_length(p_characters) < 1
     or jsonb_array_length(p_characters) > 300 then
    raise exception '캐릭터 목록은 1~300종이어야 합니다.' using errcode = '22023';
  end if;
  update private.moamoa_character_catalog set is_active = false;
  for v_record in select value from jsonb_array_elements(p_characters)
  loop
    v_id := btrim(coalesce(v_record->>'id',''));
    v_animal := btrim(coalesce(v_record->>'animal',''));
    if v_id !~ '^[a-zA-Z0-9_-]{1,60}
 or v_animal = '' or char_length(v_animal) > 40 then
      raise exception '캐릭터 식별자 또는 동물 종류가 올바르지 않습니다.' using errcode = '22023';
    end if;
    if v_animal like '%고양이%' then
      v_animal := '고양이';
    elsif v_animal = '웰시코기' or v_animal like '%강아지%' then
      v_animal := '강아지';
    end if;
    insert into private.moamoa_character_catalog(character_id,animal_group,is_active)
    values(v_id,v_animal,true)
    on conflict(character_id) do update set animal_group=excluded.animal_group,is_active=true;
    v_count := v_count + 1;
  end loop;
  return jsonb_build_object('synced',v_count);
end;
$function$;
revoke all on function public.sync_moamoa_character_catalog(jsonb) from public,anon,authenticated;
grant execute on function public.sync_moamoa_character_catalog(jsonb) to service_role;

notify pgrst,'reload schema';
