-- Animal-specific free gacha uses the same private catalog as the whole-pool draw.
-- New character rows become eligible without editing this function.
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
  if p_animal is null or p_animal not in ('토끼','곰','펭귄','고양이','판다','코알라','다람쥐','강아지','양','호랑이','햄스터') then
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
notify pgrst,'reload schema';
