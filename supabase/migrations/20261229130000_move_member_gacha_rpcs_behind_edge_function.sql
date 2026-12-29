-- Keep SECURITY DEFINER wallet/draw RPCs inaccessible to public Data API roles.
-- The authenticated gacha-ticket-orders Edge Function verifies the member session
-- and invokes these functions with service_role privileges.
drop function if exists public.draw_paid_characters(text,integer,uuid);
drop function if exists public.get_my_gacha_ticket_balance();

create or replace function public.get_my_gacha_ticket_balance(p_user_id uuid)
returns integer
language plpgsql
security definer
set search_path = ''
as $function$
declare v_balance integer;
begin
  if p_user_id is null then raise exception '회원 계정 정보가 필요합니다.' using errcode='22023'; end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values(p_user_id)
    on conflict(user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id=p_user_id;
  return coalesce(v_balance,0);
end;
$function$;
revoke all on function public.get_my_gacha_ticket_balance(uuid) from public,anon,authenticated;
grant execute on function public.get_my_gacha_ticket_balance(uuid) to service_role;

create or replace function public.draw_paid_characters(
  p_user_id uuid,
  p_animal text default null,
  p_draw_count integer default 1,
  p_request_id uuid default gen_random_uuid()
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $function$
declare
  v_balance integer;
  v_character text;
  v_ledger_id uuid;
  v_existing_count integer;
  v_existing_request_count integer;
  v_results jsonb := '[]'::jsonb;
  v_index integer;
begin
  if p_user_id is null then raise exception '회원 계정 정보가 필요합니다.' using errcode='22023'; end if;
  if p_request_id is null then raise exception '뽑기 요청 식별자가 필요합니다.' using errcode='22023'; end if;
  if p_draw_count not in (1,10) then raise exception '한 번에 1회 또는 10회 뽑기만 가능합니다.' using errcode='22023'; end if;
  if p_animal is not null and (char_length(btrim(p_animal))<1 or char_length(p_animal)>40) then
    raise exception '선택할 수 없는 동물 도감입니다.' using errcode='22023';
  end if;

  insert into public.moamoa_gacha_ticket_wallets(user_id) values(p_user_id)
    on conflict(user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets
    where user_id=p_user_id for update;

  select count(*)::integer,max((l.metadata->>'request_count')::integer)
    into v_existing_count,v_existing_request_count
  from public.moamoa_gacha_ticket_ledger l
  where l.user_id=p_user_id and l.idempotency_key like 'draw:'||p_request_id::text||':%';
  if v_existing_count>0 then
    if v_existing_request_count is distinct from p_draw_count or v_existing_count<>p_draw_count then
      raise exception '이미 처리된 뽑기 요청입니다. 새 요청으로 다시 시도해 주세요.' using errcode='22023';
    end if;
    select coalesce(jsonb_agg(jsonb_build_object(
      'character_id',d.character_id,'draw_index',(l.metadata->>'draw_index')::integer
    ) order by (l.metadata->>'draw_index')::integer),'[]'::jsonb)
    into v_results
    from public.moamoa_gacha_ticket_ledger l
    join public.moamoa_paid_gacha_draws d on d.ticket_ledger_id=l.id
    where l.user_id=p_user_id and l.idempotency_key like 'draw:'||p_request_id::text||':%';
    return jsonb_build_object('ok',true,'already_processed',true,
      'characters',v_results,'remaining_tickets',v_balance,'draw_count',p_draw_count);
  end if;

  if coalesce(v_balance,0)<p_draw_count then
    raise exception '뽑기권이 부족합니다. %장이 필요합니다.',p_draw_count using errcode='P0001';
  end if;

  for v_index in 1..p_draw_count loop
    select c.character_id into v_character
    from private.moamoa_character_catalog c
    where c.is_active and (p_animal is null or c.animal_group=p_animal)
      and not exists (
        select 1 from public.announcements a
        where a.character_id=c.character_id
          and a.announcement_type='character_news'
          and a.is_published=true
          and a.publish_at is not null
          and a.publish_at>now()
      )
    order by random() limit 1;
    if v_character is null then
      raise exception '현재 선택한 조건에서 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000';
    end if;
    v_ledger_id:=gen_random_uuid();
    insert into public.moamoa_gacha_ticket_ledger(
      id,user_id,delta,transaction_type,reference_id,idempotency_key,metadata
    ) values (
      v_ledger_id,p_user_id,-1,'draw',v_character,
      'draw:'||p_request_id::text||':'||v_index::text,
      jsonb_build_object('character_id',v_character,'request_id',p_request_id,
        'draw_index',v_index,'request_count',p_draw_count)
    );
    insert into public.moamoa_paid_gacha_draws(user_id,character_id,ticket_ledger_id)
      values(p_user_id,v_character,v_ledger_id);
    v_results:=v_results||jsonb_build_array(jsonb_build_object(
      'character_id',v_character,'draw_index',v_index
    ));
  end loop;

  update public.moamoa_gacha_ticket_wallets
    set balance=balance-p_draw_count,updated_at=now()
    where user_id=p_user_id returning balance into v_balance;
  return jsonb_build_object('ok',true,'already_processed',false,
    'characters',v_results,'remaining_tickets',v_balance,'draw_count',p_draw_count,'drawn_at',now());
end;
$function$;
revoke all on function public.draw_paid_characters(uuid,text,integer,uuid) from public,anon,authenticated;
grant execute on function public.draw_paid_characters(uuid,text,integer,uuid) to service_role;
