-- MOAMOA coupon checkout: server-side validation, reservation, redemption and audit trail.
-- Applied to Supabase project gugyczralmtvowfhulqe on 2026-11-30.

alter table public.moamoa_orders
  add column if not exists subtotal_amount_krw bigint not null default 0,
  add column if not exists discount_amount_krw bigint not null default 0,
  add column if not exists coupon_id uuid references public.moamoa_coupons(id) on delete set null,
  add column if not exists coupon_code text not null default '';

update public.moamoa_orders
set subtotal_amount_krw = total_amount_krw
where subtotal_amount_krw = 0 and total_amount_krw > 0;

alter table public.moamoa_coupons add column if not exists target_tier text not null default 'all';

do $tier$
begin
  if not exists (select 1 from pg_constraint where conrelid='public.moamoa_coupons'::regclass and conname='moamoa_coupons_target_tier_check') then
    alter table public.moamoa_coupons add constraint moamoa_coupons_target_tier_check
      check (target_tier in ('all','일반','실버','골드','VIP'));
  end if;
end $tier$;

create or replace function public.moamoa_member_tier(p_user_id uuid)
returns text language sql stable set search_path=pg_catalog,public as $tier$
  select case when coalesce(sum(total_amount_krw),0)>=300000 then 'VIP'
    when coalesce(sum(total_amount_krw),0)>=150000 then '골드'
    when coalesce(sum(total_amount_krw),0)>=50000 then '실버' else '일반' end
  from public.moamoa_orders
  where user_id=p_user_id and status in ('paid','preparing','shipped','delivered');
$tier$;
revoke all on function public.moamoa_member_tier(uuid) from public,anon,authenticated;
grant execute on function public.moamoa_member_tier(uuid) to service_role;

create table if not exists public.moamoa_coupon_redemptions (
  id uuid primary key default gen_random_uuid(),
  coupon_id uuid not null references public.moamoa_coupons(id) on delete restrict,
  user_id uuid not null references auth.users(id) on delete cascade,
  order_id uuid not null unique references public.moamoa_orders(id) on delete cascade,
  coupon_code text not null,
  discount_amount_krw bigint not null check (discount_amount_krw >= 0),
  status text not null default 'reserved' check (status in ('reserved','redeemed','released')),
  reserved_until timestamptz not null,
  redeemed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.moamoa_coupon_redemptions alter column user_id drop not null;
alter table public.moamoa_coupon_redemptions drop constraint if exists moamoa_coupon_redemptions_user_id_fkey;
alter table public.moamoa_coupon_redemptions add constraint moamoa_coupon_redemptions_user_id_fkey foreign key (user_id) references auth.users(id) on delete set null;

create unique index if not exists moamoa_coupon_one_use_per_member_idx
  on public.moamoa_coupon_redemptions(coupon_id,user_id)
  where status in ('reserved','redeemed');
create index if not exists moamoa_coupon_redemptions_user_id_idx
  on public.moamoa_coupon_redemptions(user_id);
create index if not exists moamoa_coupon_redemptions_coupon_status_idx
  on public.moamoa_coupon_redemptions(coupon_id,status,reserved_until);
create index if not exists moamoa_orders_coupon_created_idx
  on public.moamoa_orders(coupon_id,created_at desc)
  where coupon_id is not null;

alter table public.moamoa_coupon_redemptions enable row level security;
revoke all on public.moamoa_coupon_redemptions from anon, authenticated;
grant all on public.moamoa_coupon_redemptions to service_role;
revoke all on public.moamoa_coupons from anon, authenticated;
grant all on public.moamoa_coupons to service_role;
grant select on public.moamoa_orders to service_role;

create or replace function public.moamoa_member_tier_summary(p_user_id uuid)
returns jsonb language plpgsql stable set search_path=pg_catalog,public as $tiersummary$
declare v_spend bigint:=0; v_orders integer:=0; v_tier text; v_next_tier text; v_next_threshold bigint;
begin
  if p_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  select coalesce(sum(total_amount_krw),0)::bigint,count(*)::integer into v_spend,v_orders
  from public.moamoa_orders
  where user_id=p_user_id and status in ('paid','preparing','shipped','delivered');
  v_tier:=case when v_spend>=300000 then 'VIP' when v_spend>=150000 then '골드'
    when v_spend>=50000 then '실버' else '일반' end;
  v_next_tier:=case v_tier when '일반' then '실버' when '실버' then '골드' when '골드' then 'VIP' else null end;
  v_next_threshold:=case v_tier when '일반' then 50000 when '실버' then 150000 when '골드' then 300000 else null end;
  return jsonb_build_object('tier',v_tier,'total_spend_krw',v_spend,'paid_order_count',v_orders,
    'next_tier',v_next_tier,'next_threshold_krw',v_next_threshold,
    'remaining_to_next_krw',case when v_next_threshold is null then 0 else greatest(0,v_next_threshold-v_spend) end);
end;
$tiersummary$;
revoke all on function public.moamoa_member_tier_summary(uuid) from public,anon,authenticated;
grant execute on function public.moamoa_member_tier_summary(uuid) to service_role;

create or replace function public.preview_moamoa_coupon(p_code text,p_user_id uuid,p_subtotal bigint)
returns jsonb language plpgsql set search_path=pg_catalog,public as $$
declare v_coupon public.moamoa_coupons%rowtype; v_reserved integer:=0; v_discount bigint:=0; v_member_tier text;
begin
  if p_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  if p_subtotal is null or p_subtotal<1 or p_subtotal>100000000 then
    raise exception '상품 금액을 확인해 주세요.' using errcode='22023';
  end if;
  if coalesce(length(trim(p_code)),0)<3 or length(trim(p_code))>40 then
    raise exception '쿠폰 코드를 입력해 주세요.' using errcode='22023';
  end if;
  select * into v_coupon from public.moamoa_coupons where code=upper(trim(p_code)) limit 1;
  if not found or v_coupon.is_active is distinct from true or v_coupon.starts_at>now()
     or (v_coupon.ends_at is not null and v_coupon.ends_at<=now()) then
    raise exception '사용할 수 없는 쿠폰 코드입니다.' using errcode='P0001';
  end if;
  v_member_tier:=public.moamoa_member_tier(p_user_id);
  if v_coupon.target_tier<>'all' and v_coupon.target_tier<>v_member_tier then
    raise exception '이 쿠폰은 % 등급 회원 전용입니다.',v_coupon.target_tier using errcode='P0001';
  end if;
  if p_subtotal<v_coupon.min_order_amount then
    raise exception '최소 주문 금액을 충족하지 못했습니다.' using errcode='P0001';
  end if;
  if exists(select 1 from public.moamoa_coupon_redemptions r where r.coupon_id=v_coupon.id
    and r.user_id=p_user_id and (r.status='redeemed' or (r.status='reserved' and r.reserved_until>now()))) then
    raise exception '이미 사용했거나 결제 대기 중인 쿠폰입니다.' using errcode='P0001';
  end if;
  select count(*)::integer into v_reserved from public.moamoa_coupon_redemptions r
    where r.coupon_id=v_coupon.id and r.status='reserved' and r.reserved_until>now();
  if v_coupon.usage_limit is not null and v_coupon.usage_count+v_reserved>=v_coupon.usage_limit then
    raise exception '쿠폰 사용 가능 수량이 모두 소진되었습니다.' using errcode='P0001';
  end if;
  if v_coupon.discount_type='percent' then
    v_discount:=floor((p_subtotal::numeric*v_coupon.discount_value::numeric)/100)::bigint;
    if v_coupon.max_discount_amount is not null then v_discount:=least(v_discount,v_coupon.max_discount_amount); end if;
  else v_discount:=least(p_subtotal,v_coupon.discount_value::bigint);
  end if;
  v_discount:=greatest(0,least(v_discount,p_subtotal));
  return jsonb_build_object('valid',true,'coupon_id',v_coupon.id,'code',v_coupon.code,
    'discount_type',v_coupon.discount_type,'discount_value',v_coupon.discount_value,'member_tier',v_member_tier,
    'subtotal_amount_krw',p_subtotal,'discount_amount_krw',v_discount,
    'total_amount_krw',p_subtotal-v_discount);
end;
$$;

create or replace function public.handle_moamoa_coupon_redemption()
returns trigger language plpgsql set search_path=pg_catalog,public as $$
declare v_coupon_id uuid;
begin
  if old.status is distinct from new.status and new.status='paid' and new.payment_status='paid' then
    update public.moamoa_coupon_redemptions set status='redeemed',redeemed_at=now(),updated_at=now()
      where order_id=new.id and status='reserved' returning coupon_id into v_coupon_id;
    if v_coupon_id is not null then
      update public.moamoa_coupons set usage_count=usage_count+1,updated_at=now() where id=v_coupon_id;
    end if;
  elsif old.status is distinct from new.status and new.status='cancelled' then
    update public.moamoa_coupon_redemptions set status='released',updated_at=now()
      where order_id=new.id and status='reserved';
  end if;
  return new;
end;
$$;

drop trigger if exists moamoa_coupon_redemption_order_status on public.moamoa_orders;
create trigger moamoa_coupon_redemption_order_status after update of status on public.moamoa_orders
for each row execute function public.handle_moamoa_coupon_redemption();

create or replace function public.create_moamoa_order(
  p_idempotency_key text,p_customer jsonb,p_items jsonb,p_user_id uuid,p_coupon_code text
) returns jsonb language plpgsql set search_path=pg_catalog,public as $$
declare
  v_existing public.moamoa_orders%rowtype; v_item jsonb; v_product public.moamoa_products%rowtype;
  v_product_id uuid; v_qty integer; v_subtotal bigint:=0; v_discount bigint:=0; v_total bigint:=0;
  v_snapshot jsonb:='[]'::jsonb; v_order_id uuid; v_order_number text;
  v_expires timestamptz:=now()+interval '15 minutes'; v_coupon public.moamoa_coupons%rowtype;
  v_coupon_code text:=nullif(upper(trim(coalesce(p_coupon_code,''))),''); v_reserved integer:=0; v_member_tier text;
begin
  if p_idempotency_key is null or length(p_idempotency_key)<16 or length(p_idempotency_key)>120 then
    raise exception '주문 요청 키가 올바르지 않습니다.' using errcode='22023';
  end if;
  if p_user_id is null then raise exception '로그인이 필요합니다.' using errcode='28000'; end if;
  if jsonb_typeof(p_customer)<>'object' or jsonb_typeof(p_items)<>'array'
     or jsonb_array_length(p_items)<1 or jsonb_array_length(p_items)>50 then
    raise exception '주문 정보가 올바르지 않습니다.' using errcode='22023';
  end if;
  if length(trim(coalesce(p_customer->>'name',''))) not between 2 and 60
     or length(trim(coalesce(p_customer->>'email',''))) not between 5 and 254
     or (p_customer->>'email') !~* '^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$'
     or length(regexp_replace(coalesce(p_customer->>'phone',''),'[^0-9]','','g')) not between 9 and 15
     or length(trim(coalesce(p_customer->>'postcode',''))) not between 3 and 12
     or length(trim(coalesce(p_customer->>'address',''))) not between 5 and 300
     or length(coalesce(p_customer->>'address_detail',''))>200
     or length(coalesce(p_customer->>'note',''))>1000 then
    raise exception '주문자·연락처·배송지 정보를 확인해 주세요.' using errcode='22023';
  end if;
  if exists(select 1 from jsonb_array_elements(p_items) e
    where coalesce(e->>'product_id','') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
       or coalesce(e->>'quantity','') !~ '^[1-9][0-9]{0,2}$') then
    raise exception '상품 또는 수량 정보가 올바르지 않습니다.' using errcode='22023';
  end if;
  if (select count(*) from (select e->>'product_id' from jsonb_array_elements(p_items) e group by 1) d)
     <>jsonb_array_length(p_items) then
    raise exception '같은 상품이 중복 전달됐습니다. 장바구니를 새로고침해 주세요.' using errcode='22023';
  end if;

  perform pg_advisory_xact_lock(hashtextextended(p_idempotency_key,0));
  select * into v_existing from public.moamoa_orders where idempotency_key=p_idempotency_key;
  if found then
    if v_existing.user_id is distinct from p_user_id then
      raise exception '다른 회원의 주문 요청 키는 사용할 수 없습니다.' using errcode='42501';
    end if;
    return jsonb_build_object('success',true,'replayed',true,'order',
      jsonb_build_object('id',v_existing.id,'order_number',v_existing.order_number,'status',v_existing.status,
        'subtotal_amount_krw',v_existing.subtotal_amount_krw,'discount_amount_krw',v_existing.discount_amount_krw,
        'total_amount_krw',v_existing.total_amount_krw,'coupon_code',v_existing.coupon_code,
        'reservation_expires_at',v_existing.reservation_expires_at));
  end if;

  perform pg_advisory_xact_lock(hashtextextended('moamoa-user:'||p_user_id::text,0));
  if (select count(*) from public.moamoa_orders where user_id=p_user_id and status='pending_payment'
    and reservation_expires_at>now())>=5 then
    raise exception '결제 대기 중인 주문이 5건입니다. 기존 주문을 취소하거나 예약 만료 후 다시 시도해 주세요.' using errcode='P0001';
  end if;

  if v_coupon_code is not null then
    select * into v_coupon from public.moamoa_coupons where code=v_coupon_code for update;
    if not found or v_coupon.is_active is distinct from true or v_coupon.starts_at>now()
       or (v_coupon.ends_at is not null and v_coupon.ends_at<=now()) then
      raise exception '사용할 수 없는 쿠폰 코드입니다.' using errcode='P0001';
    end if;
    v_member_tier:=public.moamoa_member_tier(p_user_id);
    if v_coupon.target_tier<>'all' and v_coupon.target_tier<>v_member_tier then
      raise exception '이 쿠폰은 % 등급 회원 전용입니다.',v_coupon.target_tier using errcode='P0001';
    end if;
    update public.moamoa_coupon_redemptions set status='released',updated_at=now()
      where coupon_id=v_coupon.id and user_id=p_user_id and status='reserved' and reserved_until<=now();
    if exists(select 1 from public.moamoa_coupon_redemptions where coupon_id=v_coupon.id
      and user_id=p_user_id and status in ('reserved','redeemed')) then
      raise exception '이미 사용했거나 결제 대기 중인 쿠폰입니다.' using errcode='P0001';
    end if;
    select count(*)::integer into v_reserved from public.moamoa_coupon_redemptions
      where coupon_id=v_coupon.id and status='reserved' and reserved_until>now();
    if v_coupon.usage_limit is not null and v_coupon.usage_count+v_reserved>=v_coupon.usage_limit then
      raise exception '쿠폰 사용 가능 수량이 모두 소진되었습니다.' using errcode='P0001';
    end if;
  end if;

  for v_item in select value from jsonb_array_elements(p_items) loop
    v_product_id:=(v_item->>'product_id')::uuid; v_qty:=(v_item->>'quantity')::integer;
    select * into v_product from public.moamoa_products where id=v_product_id for update;
    if not found or v_product.is_active is distinct from true then
      raise exception '판매 중이 아니거나 존재하지 않는 상품이 포함되어 있습니다.' using errcode='P0001';
    end if;
    if v_product.stock_quantity<v_qty then
      raise exception '상품 "%"의 재고가 부족합니다. 현재 재고: %',v_product.name,v_product.stock_quantity using errcode='P0001';
    end if;
    update public.moamoa_products set stock_quantity=stock_quantity-v_qty,updated_at=now() where id=v_product_id;
    v_subtotal:=v_subtotal+(v_product.price_krw*v_qty);
    v_snapshot:=v_snapshot||jsonb_build_array(jsonb_build_object(
      'product_id',v_product.id,'sku',v_product.sku,'name',v_product.name,'image_url',v_product.image_url,
      'unit_price_krw',v_product.price_krw,'quantity',v_qty,'line_total_krw',v_product.price_krw*v_qty));
  end loop;

  if v_coupon_code is not null then
    if v_subtotal<v_coupon.min_order_amount then
      raise exception '최소 주문 금액을 충족하지 못했습니다.' using errcode='P0001';
    end if;
    if v_coupon.discount_type='percent' then
      v_discount:=floor((v_subtotal::numeric*v_coupon.discount_value::numeric)/100)::bigint;
      if v_coupon.max_discount_amount is not null then v_discount:=least(v_discount,v_coupon.max_discount_amount); end if;
    else v_discount:=least(v_subtotal,v_coupon.discount_value::bigint);
    end if;
    v_discount:=greatest(0,least(v_discount,v_subtotal));
  end if;
  v_total:=v_subtotal-v_discount;
  v_order_number:='MM'||to_char(now() at time zone 'Asia/Seoul','YYMMDD')||
    upper(substr(replace(gen_random_uuid()::text,'-',''),1,8));
  insert into public.moamoa_orders(
    order_number,idempotency_key,user_id,customer_name,customer_email,customer_phone,
    shipping_postcode,shipping_address,shipping_address_detail,items,
    subtotal_amount_krw,discount_amount_krw,coupon_id,coupon_code,total_amount_krw,
    status,payment_status,customer_note,reservation_expires_at
  ) values (
    v_order_number,p_idempotency_key,p_user_id,trim(p_customer->>'name'),
    lower(trim(p_customer->>'email')),regexp_replace(p_customer->>'phone','[^0-9]','','g'),
    trim(p_customer->>'postcode'),trim(p_customer->>'address'),trim(coalesce(p_customer->>'address_detail','')),
    v_snapshot,v_subtotal,v_discount,case when v_coupon_code is null then null else v_coupon.id end,
    coalesce(v_coupon_code,''),v_total,'pending_payment','unverified',trim(coalesce(p_customer->>'note','')),v_expires
  ) returning id into v_order_id;

  if v_coupon_code is not null then
    insert into public.moamoa_coupon_redemptions(
      coupon_id,user_id,order_id,coupon_code,discount_amount_krw,status,reserved_until
    ) values(v_coupon.id,p_user_id,v_order_id,v_coupon.code,v_discount,'reserved',v_expires);
  end if;
  return jsonb_build_object('success',true,'replayed',false,'order',
    jsonb_build_object('id',v_order_id,'order_number',v_order_number,'status','pending_payment',
      'subtotal_amount_krw',v_subtotal,'discount_amount_krw',v_discount,'coupon_code',coalesce(v_coupon_code,''),'member_tier',v_member_tier,
      'total_amount_krw',v_total,'reservation_expires_at',v_expires));
end;
$$;

create or replace function public.create_moamoa_order(p_idempotency_key text,p_customer jsonb,p_items jsonb,p_user_id uuid)
returns jsonb language sql set search_path=pg_catalog,public as $$
  select public.create_moamoa_order(p_idempotency_key,p_customer,p_items,p_user_id,null::text);
$$;

revoke all on function public.preview_moamoa_coupon(text,uuid,bigint) from public,anon,authenticated;
grant execute on function public.preview_moamoa_coupon(text,uuid,bigint) to service_role;
revoke all on function public.create_moamoa_order(text,jsonb,jsonb,uuid,text) from public,anon,authenticated;
grant execute on function public.create_moamoa_order(text,jsonb,jsonb,uuid,text) to service_role;
revoke all on function public.create_moamoa_order(text,jsonb,jsonb,uuid) from public,anon,authenticated;
grant execute on function public.create_moamoa_order(text,jsonb,jsonb,uuid) to service_role;
revoke all on function public.handle_moamoa_coupon_redemption() from public,anon,authenticated;
