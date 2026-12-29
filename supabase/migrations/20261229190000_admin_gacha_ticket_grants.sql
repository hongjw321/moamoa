create or replace function public.admin_grant_gacha_tickets(
  p_user_id uuid,
  p_amount integer,
  p_reason text,
  p_actor_email text,
  p_request_id uuid
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $function$
declare
  v_balance integer;
  v_existing public.moamoa_gacha_ticket_ledger%rowtype;
  v_ledger_id uuid := gen_random_uuid();
  v_reason text := pg_catalog.left(pg_catalog.btrim(coalesce(p_reason,'')),300);
  v_actor text := pg_catalog.left(pg_catalog.btrim(coalesce(p_actor_email,'')),254);
  v_key text := 'admin_grant:' || p_request_id::text;
begin
  if p_user_id is null or p_request_id is null then
    raise exception '회원 또는 요청 정보가 올바르지 않습니다.' using errcode='22023';
  end if;
  if p_amount is null or p_amount < 1 or p_amount > 10000 then
    raise exception '지급 수량은 1~10,000장으로 입력해 주세요.' using errcode='22023';
  end if;
  if v_reason = '' or v_actor = '' then
    raise exception '지급 사유와 관리자 정보가 필요합니다.' using errcode='22023';
  end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id)
  values (p_user_id) on conflict (user_id) do nothing;
  select balance into v_balance
  from public.moamoa_gacha_ticket_wallets
  where user_id=p_user_id for update;
  select * into v_existing
  from public.moamoa_gacha_ticket_ledger
  where user_id=p_user_id and idempotency_key=v_key;
  if found then
    return pg_catalog.jsonb_build_object(
      'ok',true,'already_granted',true,'granted',v_existing.delta,
      'balance',v_balance,'ledger_id',v_existing.id
    );
  end if;
  if v_balance > 2000000000-p_amount then
    raise exception '회원의 뽑기권 잔액 한도를 초과합니다.' using errcode='22003';
  end if;
  update public.moamoa_gacha_ticket_wallets
  set balance=balance+p_amount,updated_at=pg_catalog.now()
  where user_id=p_user_id returning balance into v_balance;
  insert into public.moamoa_gacha_ticket_ledger(
    id,user_id,delta,transaction_type,reference_id,idempotency_key,metadata
  ) values (
    v_ledger_id,p_user_id,p_amount,'admin_adjustment','admin:'||v_actor,v_key,
    pg_catalog.jsonb_build_object('reason',v_reason,'actor_email',v_actor,'source','manager_manual_grant')
  );
  return pg_catalog.jsonb_build_object(
    'ok',true,'already_granted',false,'granted',p_amount,
    'balance',v_balance,'ledger_id',v_ledger_id
  );
end;
$function$;
revoke all on function public.admin_grant_gacha_tickets(uuid,integer,text,text,uuid) from public, anon, authenticated;
grant execute on function public.admin_grant_gacha_tickets(uuid,integer,text,text,uuid) to service_role;
