create or replace function public.draw_paid_character(p_animal text default null,p_request_id uuid default gen_random_uuid())
returns jsonb language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid(); v_balance integer; v_character text; v_ledger_id uuid; v_existing boolean := false;
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode = '28000'; end if;
  if p_request_id is null then raise exception '뽑기 요청 식별자가 필요합니다.' using errcode = '22023'; end if;
  if p_animal is not null and (char_length(btrim(p_animal)) < 1 or char_length(p_animal) > 40) then raise exception '선택할 수 없는 동물 도감입니다.' using errcode = '22023'; end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values(v_user_id) on conflict(user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id=v_user_id for update;
  select l.id,d.character_id into v_ledger_id,v_character
  from public.moamoa_gacha_ticket_ledger l join public.moamoa_paid_gacha_draws d on d.ticket_ledger_id=l.id
  where l.user_id=v_user_id and l.idempotency_key='draw:'||p_request_id::text;
  v_existing:=found;
  if v_existing then return jsonb_build_object('ok',true,'already_processed',true,'character_id',v_character,'remaining_tickets',v_balance); end if;
  if coalesce(v_balance,0)<1 then raise exception '보유한 뽑기권이 없습니다. 먼저 충전해 주세요.' using errcode='P0001'; end if;
  select c.character_id into v_character from private.moamoa_character_catalog c
  where c.is_active and (p_animal is null or c.animal_group=p_animal)
    and not exists(select 1 from public.announcements a where a.character_id=c.character_id and a.announcement_type='character_news' and a.is_published=true and a.publish_at is not null and a.publish_at>now())
  order by random() limit 1;
  if v_character is null then raise exception '현재 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000'; end if;
  update public.moamoa_gacha_ticket_wallets set balance=balance-1,updated_at=now() where user_id=v_user_id returning balance into v_balance;
  v_ledger_id:=gen_random_uuid();
  insert into public.moamoa_gacha_ticket_ledger(id,user_id,delta,transaction_type,reference_id,idempotency_key,metadata)
  values(v_ledger_id,v_user_id,-1,'draw',v_character,'draw:'||p_request_id::text,jsonb_build_object('character_id',v_character));
  insert into public.moamoa_paid_gacha_draws(user_id,character_id,ticket_ledger_id) values(v_user_id,v_character,v_ledger_id);
  return jsonb_build_object('ok',true,'already_processed',false,'character_id',v_character,'remaining_tickets',v_balance,'drawn_at',now());
end;
$function$;
drop function if exists public.draw_paid_character(text);
revoke all on function public.draw_paid_character(text,uuid) from public,anon;
grant execute on function public.draw_paid_character(text,uuid) to authenticated;
