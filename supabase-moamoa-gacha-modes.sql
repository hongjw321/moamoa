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
