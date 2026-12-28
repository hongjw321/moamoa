-- Fix catalogue sync failure observed in admin-users save_site_design logs.
-- The project's database guard rejects UPDATE statements without WHERE.
create or replace function public.sync_moamoa_character_catalog(p_characters jsonb)
returns jsonb
language plpgsql
security definer
set search_path to 'pg_catalog', 'public', 'private'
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

  update private.moamoa_character_catalog
     set is_active = false
   where is_active is distinct from false;

  for v_record in select value from jsonb_array_elements(p_characters)
  loop
    v_id := btrim(coalesce(v_record->>'id',''));
    v_animal := btrim(coalesce(v_record->>'animal',''));
    if v_id !~ '^[a-zA-Z0-9_-]{1,60}$'
       or v_animal = ''
       or char_length(v_animal) > 40 then
      raise exception '캐릭터 식별자 또는 동물 종류가 올바르지 않습니다.' using errcode = '22023';
    end if;
    if v_animal like '%고양이%' then
      v_animal := '고양이';
    elsif v_animal = '웰시코기' or v_animal like '%강아지%' then
      v_animal := '강아지';
    end if;
    insert into private.moamoa_character_catalog(character_id, animal_group, is_active)
    values (v_id, v_animal, true)
    on conflict (character_id) do update
      set animal_group = excluded.animal_group, is_active = true;
    v_count := v_count + 1;
  end loop;

  return jsonb_build_object('synced', v_count);
end;
$function$;
