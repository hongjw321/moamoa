-- MOAMOA ticket package purchases and atomic single / ten-character draws.
create table if not exists public.moamoa_gacha_ticket_orders (
  id uuid primary key default gen_random_uuid(),
  order_number text not null unique,
  user_id uuid not null references auth.users(id) on delete cascade,
  package_id text not null,
  package_name text not null,
  ticket_count integer not null check (ticket_count in (1,5,10)),
  total_amount_krw integer not null check (total_amount_krw between 100 and 1000000),
  idempotency_key text not null,
  status text not null default 'pending_payment' check (status in ('pending_payment','paid','cancelled','refunded')),
  payment_status text not null default 'unverified' check (payment_status in ('unverified','processing','paid','failed','cancelled','refunded')),
  payment_provider text not null default '',
  payment_transaction_id text not null default '',
  reservation_expires_at timestamptz not null default (now()+interval '15 minutes'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(user_id,idempotency_key)
);
create index if not exists moamoa_gacha_ticket_orders_user_created_idx
  on public.moamoa_gacha_ticket_orders(user_id,created_at desc);
alter table public.moamoa_gacha_ticket_orders enable row level security;
drop policy if exists "Members can read own gacha ticket orders" on public.moamoa_gacha_ticket_orders;
create policy "Members can read own gacha ticket orders"
  on public.moamoa_gacha_ticket_orders for select to authenticated
  using ((select auth.uid())=user_id);
revoke all on public.moamoa_gacha_ticket_orders from anon,authenticated;
grant select on public.moamoa_gacha_ticket_orders to authenticated;
grant all on public.moamoa_gacha_ticket_orders to service_role;

create or replace function public.credit_gacha_tickets(p_order_id uuid)
returns jsonb language plpgsql security definer set search_path = ''
as $function$
declare v_order public.moamoa_gacha_ticket_orders%rowtype; v_balance integer; v_ledger_id uuid;
begin
  select * into v_order from public.moamoa_gacha_ticket_orders where id=p_order_id for update;
  if not found then raise exception '뽑기권 주문을 찾을 수 없습니다.' using errcode='P0002'; end if;
  if v_order.status<>'paid' or v_order.payment_status<>'paid' then raise exception '결제가 확인되지 않은 주문입니다.' using errcode='55000'; end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values(v_order.user_id) on conflict(user_id) do nothing;
  select id into v_ledger_id from public.moamoa_gacha_ticket_ledger
    where user_id=v_order.user_id and idempotency_key='purchase:'||v_order.id::text;
  if v_ledger_id is null then
    update public.moamoa_gacha_ticket_wallets set balance=balance+v_order.ticket_count,updated_at=now()
      where user_id=v_order.user_id returning balance into v_balance;
    insert into public.moamoa_gacha_ticket_ledger(user_id,delta,transaction_type,reference_id,idempotency_key,metadata)
    values(v_order.user_id,v_order.ticket_count,'purchase',v_order.order_number,'purchase:'||v_order.id::text,
      jsonb_build_object('package_id',v_order.package_id,'package_name',v_order.package_name,
        'ticket_count',v_order.ticket_count,'amount_krw',v_order.total_amount_krw));
  else
    select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id=v_order.user_id;
  end if;
  return jsonb_build_object('ok',true,'remaining_tickets',coalesce(v_balance,0),'ticket_count',v_order.ticket_count,'order_number',v_order.order_number);
end;
$function$;
revoke all on function public.credit_gacha_tickets(uuid) from public,anon,authenticated;
grant execute on function public.credit_gacha_tickets(uuid) to service_role;

create or replace function public.draw_paid_characters(p_animal text default null,p_draw_count integer default 1,p_request_id uuid default gen_random_uuid())
returns jsonb language plpgsql security definer set search_path = ''
as $function$
declare
  v_user_id uuid:=auth.uid(); v_balance integer; v_character text; v_ledger_id uuid;
  v_existing_count integer; v_existing_request_count integer; v_results jsonb:='[]'::jsonb; v_index integer;
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  if p_request_id is null then raise exception '뽑기 요청 식별자가 필요합니다.' using errcode='22023'; end if;
  if p_draw_count not in (1,10) then raise exception '한 번에 1회 또는 10회 뽑기만 가능합니다.' using errcode='22023'; end if;
  if p_animal is not null and (char_length(btrim(p_animal))<1 or char_length(p_animal)>40) then raise exception '선택할 수 없는 동물 도감입니다.' using errcode='22023'; end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values(v_user_id) on conflict(user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id=v_user_id for update;
  select count(*)::integer,max((l.metadata->>'request_count')::integer) into v_existing_count,v_existing_request_count
    from public.moamoa_gacha_ticket_ledger l
    where l.user_id=v_user_id and l.idempotency_key like 'draw:'||p_request_id::text||':%';
  if v_existing_count>0 then
    if v_existing_request_count is distinct from p_draw_count or v_existing_count<>p_draw_count then
      raise exception '이미 처리된 뽑기 요청입니다. 새 요청으로 다시 시도해 주세요.' using errcode='22023';
    end if;
    select coalesce(jsonb_agg(jsonb_build_object('character_id',d.character_id,'draw_index',(l.metadata->>'draw_index')::integer)
      order by (l.metadata->>'draw_index')::integer),'[]'::jsonb) into v_results
    from public.moamoa_gacha_ticket_ledger l
    join public.moamoa_paid_gacha_draws d on d.ticket_ledger_id=l.id
    where l.user_id=v_user_id and l.idempotency_key like 'draw:'||p_request_id::text||':%';
    return jsonb_build_object('ok',true,'already_processed',true,'characters',v_results,'remaining_tickets',v_balance,'draw_count',p_draw_count);
  end if;
  if coalesce(v_balance,0)<p_draw_count then raise exception '뽑기권이 부족합니다. %장이 필요합니다.',p_draw_count using errcode='P0001'; end if;
  for v_index in 1..p_draw_count loop
    select c.character_id into v_character from private.moamoa_character_catalog c
    where c.is_active and (p_animal is null or c.animal_group=p_animal)
      and not exists(select 1 from public.announcements a where a.character_id=c.character_id
        and a.announcement_type='character_news' and a.is_published=true and a.publish_at is not null and a.publish_at>now())
    order by random() limit 1;
    if v_character is null then raise exception '현재 선택한 조건에서 뽑을 수 있는 캐릭터가 없습니다.' using errcode='55000'; end if;
    v_ledger_id:=gen_random_uuid();
    insert into public.moamoa_gacha_ticket_ledger(id,user_id,delta,transaction_type,reference_id,idempotency_key,metadata)
    values(v_ledger_id,v_user_id,-1,'draw',v_character,'draw:'||p_request_id::text||':'||v_index::text,
      jsonb_build_object('character_id',v_character,'request_id',p_request_id,'draw_index',v_index,'request_count',p_draw_count));
    insert into public.moamoa_paid_gacha_draws(user_id,character_id,ticket_ledger_id) values(v_user_id,v_character,v_ledger_id);
    v_results:=v_results||jsonb_build_array(jsonb_build_object('character_id',v_character,'draw_index',v_index));
  end loop;
  update public.moamoa_gacha_ticket_wallets set balance=balance-p_draw_count,updated_at=now()
    where user_id=v_user_id returning balance into v_balance;
  return jsonb_build_object('ok',true,'already_processed',false,'characters',v_results,'remaining_tickets',v_balance,'draw_count',p_draw_count,'drawn_at',now());
end;
$function$;
revoke all on function public.draw_paid_characters(text,integer,uuid) from public,anon;
grant execute on function public.draw_paid_characters(text,integer,uuid) to authenticated;

update public.moamoa_site_settings
set settings=jsonb_set(coalesce(settings,'{}'::jsonb),'{gacha_ticket_packages}',
  '[{"id":"ticket_1","name":"뽑기권 1장","tickets":1,"price_krw":1000,"active":true},{"id":"ticket_5","name":"뽑기권 5장","tickets":5,"price_krw":4500,"active":true},{"id":"ticket_10","name":"뽑기권 10장","tickets":10,"price_krw":8000,"active":true}]'::jsonb,true)
where setting_key='homepage' and not(coalesce(settings,'{}'::jsonb) ? 'gacha_ticket_packages');
