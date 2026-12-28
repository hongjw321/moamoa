-- Scheduled character releases are enforced by the database, not only by homepage presentation.
-- A published character_news announcement with a future publish_at keeps its linked character
-- out of both gacha pools and the public collection catalogue until the release timestamp.

create or replace function private.moamoa_draw_free_character()
returns jsonb language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid();
  v_character text;
  v_drawn_at timestamptz;
  v_characters text[];
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  select array_agg(c.character_id order by c.character_id) into v_characters
  from private.moamoa_character_catalog c
  where c.is_active
    and not exists (
      select 1 from public.announcements a
      where a.character_id = c.character_id
        and a.announcement_type = 'character_news'
        and a.is_published = true
        and a.publish_at is not null
        and a.publish_at > now()
    );
  if coalesce(cardinality(v_characters),0)=0 then
    raise exception '현재 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000';
  end if;
  v_character:=v_characters[1+floor(random()*cardinality(v_characters))::integer];
  insert into public.moamoa_gacha_draws(user_id,character_id) values(v_user_id,v_character)
  on conflict(user_id) do nothing returning character_id,drawn_at into v_character,v_drawn_at;
  if found then return jsonb_build_object('ok',true,'already_used',false,'character_id',v_character,'drawn_at',v_drawn_at); end if;
  select character_id,drawn_at into v_character,v_drawn_at from public.moamoa_gacha_draws where user_id=v_user_id;
  return jsonb_build_object('ok',false,'already_used',true,'character_id',v_character,'drawn_at',v_drawn_at);
end;
$function$;

create or replace function private.moamoa_draw_free_character_for_animal(p_animal text)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid();
  v_character text;
  v_drawn_at timestamptz;
  v_characters text[];
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  if p_animal is null or char_length(btrim(p_animal)) < 1 or char_length(p_animal) > 40 then
    raise exception '선택할 수 없는 동물 도감입니다.' using errcode='22023';
  end if;
  select array_agg(c.character_id order by c.character_id) into v_characters
  from private.moamoa_character_catalog c
  where c.is_active and c.animal_group = p_animal
    and not exists (
      select 1 from public.announcements a
      where a.character_id = c.character_id
        and a.announcement_type = 'character_news'
        and a.is_published = true
        and a.publish_at is not null
        and a.publish_at > now()
    );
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

create or replace function private.moamoa_get_available_character_catalog()
returns table(character_id text, animal_group text)
language sql stable security definer set search_path = pg_catalog, public
as $function$
  select c.character_id, c.animal_group
  from private.moamoa_character_catalog c
  where c.is_active
    and not exists (
      select 1 from public.announcements a
      where a.character_id = c.character_id
        and a.announcement_type = 'character_news'
        and a.is_published = true
        and a.publish_at is not null
        and a.publish_at > now()
    )
  order by c.animal_group, c.character_id;
$function$;
revoke all on function private.moamoa_get_available_character_catalog() from public, anon, authenticated;
grant execute on function private.moamoa_get_available_character_catalog() to anon, authenticated;
grant usage on schema private to anon, authenticated;

create or replace function public.get_available_character_catalog()
returns table(character_id text, animal_group text)
language sql stable security invoker set search_path = pg_catalog, public
as $function$
  select * from private.moamoa_get_available_character_catalog();
$function$;
revoke all on function public.get_available_character_catalog() from public;
grant execute on function public.get_available_character_catalog() to anon, authenticated;
notify pgrst, 'reload schema';
