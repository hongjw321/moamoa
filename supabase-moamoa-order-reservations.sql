-- MOAMOA order reservation lifecycle.
-- Stock is restored only for stocked items; made-to-order items never reserve inventory.
-- Orders reserve stock for 15 minutes while awaiting payment. The reservation
-- is released automatically if no verified payment arrives before expiry.
alter table public.moamoa_orders
  add column if not exists idempotency_key text,
  add column if not exists reservation_expires_at timestamptz;
create unique index if not exists moamoa_orders_idempotency_key_uidx
  on public.moamoa_orders(idempotency_key) where idempotency_key is not null;
create index if not exists moamoa_orders_expiring_reservations_idx
  on public.moamoa_orders(reservation_expires_at)
  where status = 'pending_payment';

create or replace function public.create_moamoa_order(
  p_idempotency_key text,
  p_customer jsonb,
  p_items jsonb,
  p_user_id uuid
) returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_existing public.moamoa_orders%rowtype;
  v_item jsonb;
  v_product public.moamoa_products%rowtype;
  v_product_id uuid;
  v_qty integer;
  v_total bigint := 0;
  v_snapshot jsonb := '[]'::jsonb;
  v_order_id uuid;
  v_order_number text;
  v_expires timestamptz := now() + interval '15 minutes';
begin
  if p_idempotency_key is null or length(p_idempotency_key) < 16 or length(p_idempotency_key) > 120 then
    raise exception '주문 요청 키가 올바르지 않습니다.' using errcode = '22023';
  end if;
  if p_user_id is null then
    raise exception '로그인이 필요합니다.' using errcode = '28000';
  end if;
  if jsonb_typeof(p_customer) <> 'object' or jsonb_typeof(p_items) <> 'array'
     or jsonb_array_length(p_items) < 1 or jsonb_array_length(p_items) > 50 then
    raise exception '주문 정보가 올바르지 않습니다.' using errcode = '22023';
  end if;
  if length(trim(coalesce(p_customer->>'name',''))) not between 2 and 60
     or length(trim(coalesce(p_customer->>'email',''))) not between 5 and 254
     or (p_customer->>'email') !~* '^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$'
     or length(regexp_replace(coalesce(p_customer->>'phone',''), '[^0-9]', '', 'g')) not between 9 and 15
     or length(trim(coalesce(p_customer->>'postcode',''))) not between 3 and 12
     or length(trim(coalesce(p_customer->>'address',''))) not between 5 and 300
     or length(coalesce(p_customer->>'address_detail','')) > 200
     or length(coalesce(p_customer->>'note','')) > 1000 then
    raise exception '주문자·연락처·배송지 정보를 확인해 주세요.' using errcode = '22023';
  end if;
  if exists (
    select 1 from jsonb_array_elements(p_items) e
    where coalesce(e->>'product_id','') !~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
       or coalesce(e->>'quantity','') !~ '^[1-9][0-9]{0,2}$'
  ) then
    raise exception '상품 또는 수량 정보가 올바르지 않습니다.' using errcode = '22023';
  end if;
  if (select count(*) from (select e->>'product_id' from jsonb_array_elements(p_items) e group by 1) d)
       <> jsonb_array_length(p_items) then
    raise exception '같은 상품이 중복 전달됐습니다. 장바구니를 새로고침해 주세요.' using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(hashtextextended(p_idempotency_key, 0));
  select * into v_existing from public.moamoa_orders where idempotency_key = p_idempotency_key;
  if found then
    if v_existing.user_id is distinct from p_user_id then
      raise exception '다른 회원의 주문 요청 키는 사용할 수 없습니다.' using errcode='42501';
    end if;
    return jsonb_build_object(
      'success', true, 'replayed', true,
      'order', jsonb_build_object('id',v_existing.id,'order_number',v_existing.order_number,
        'status',v_existing.status,'total_amount_krw',v_existing.total_amount_krw,
        'reservation_expires_at',v_existing.reservation_expires_at)
    );
  end if;

  -- Serialize concurrent reservations per member and limit stock-lock abuse.
  perform pg_advisory_xact_lock(hashtextextended('moamoa-user:' || p_user_id::text, 0));
  if (select count(*) from public.moamoa_orders
      where user_id=p_user_id and status='pending_payment'
        and reservation_expires_at > now()) >= 5 then
    raise exception '결제 대기 중인 주문이 5건입니다. 기존 주문을 취소하거나 예약 만료 후 다시 시도해 주세요.'
      using errcode='P0001';
  end if;

  for v_item in select value from jsonb_array_elements(p_items)
  loop
    v_product_id := (v_item->>'product_id')::uuid;
    v_qty := (v_item->>'quantity')::integer;
    select * into v_product from public.moamoa_products where id = v_product_id for update;
    if not found or v_product.is_active is distinct from true then
      raise exception '판매 중이 아니거나 존재하지 않는 상품이 포함되어 있습니다.' using errcode = 'P0001';
    end if;
    if v_product.stock_quantity < v_qty then
      raise exception '상품 "%"의 재고가 부족합니다. 현재 재고: %', v_product.name, v_product.stock_quantity using errcode = 'P0001';
    end if;
    update public.moamoa_products
      set stock_quantity = stock_quantity - v_qty, updated_at = now()
      where id = v_product_id;
    v_total := v_total + (v_product.price_krw * v_qty);
    v_snapshot := v_snapshot || jsonb_build_array(jsonb_build_object(
      'product_id',v_product.id,'sku',v_product.sku,'name',v_product.name,
      'image_url',v_product.image_url,'unit_price_krw',v_product.price_krw,
      'quantity',v_qty,'line_total_krw',v_product.price_krw * v_qty
    ));
  end loop;

  v_order_number := 'MM' || to_char(now() at time zone 'Asia/Seoul','YYMMDD') ||
    upper(substr(replace(gen_random_uuid()::text,'-',''),1,8));
  insert into public.moamoa_orders(
    order_number,idempotency_key,user_id,customer_name,customer_email,customer_phone,
    shipping_postcode,shipping_address,shipping_address_detail,items,total_amount_krw,
    status,payment_status,customer_note,reservation_expires_at
  ) values (
    v_order_number,p_idempotency_key,p_user_id,trim(p_customer->>'name'),
    lower(trim(p_customer->>'email')),regexp_replace(p_customer->>'phone','[^0-9]','','g'),
    trim(p_customer->>'postcode'),trim(p_customer->>'address'),
    trim(coalesce(p_customer->>'address_detail','')),v_snapshot,v_total,
    'pending_payment','unverified',trim(coalesce(p_customer->>'note','')),v_expires
  ) returning id into v_order_id;

  return jsonb_build_object(
    'success',true,'replayed',false,
    'order',jsonb_build_object('id',v_order_id,'order_number',v_order_number,
      'status','pending_payment','total_amount_krw',v_total,'reservation_expires_at',v_expires)
  );
end;
$$;

create or replace function public.expire_moamoa_order_reservations()
returns integer
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_order record;
  v_item jsonb;
  v_released integer := 0;
begin
  for v_order in
    select id,items from public.moamoa_orders
    where status = 'pending_payment'
      and payment_status in ('unverified','pending')
      and reservation_expires_at is not null
      and reservation_expires_at <= now()
    order by reservation_expires_at
    for update skip locked
  loop
    update public.moamoa_orders
      set status='cancelled',payment_status='cancelled',updated_at=now(),
          admin_note=concat_ws(E'\n',nullif(admin_note,''),'미결제 재고 예약 시간 만료로 자동 취소')
      where id=v_order.id and status='pending_payment';
    if not found then continue; end if;
    for v_item in select value from jsonb_array_elements(v_order.items)
    loop
      update public.moamoa_products
        set stock_quantity=stock_quantity+(v_item->>'quantity')::integer,updated_at=now()
        where id=(v_item->>'product_id')::uuid
          and coalesce(v_item->>'fulfillment_mode','stocked')='stocked';
    end loop;
    v_released := v_released + 1;
  end loop;
  return v_released;
end;
$$;

revoke all on function public.create_moamoa_order(text,jsonb,jsonb,uuid) from public, anon, authenticated;
grant execute on function public.create_moamoa_order(text,jsonb,jsonb,uuid) to service_role;
revoke all on function public.expire_moamoa_order_reservations() from public, anon, authenticated;
grant execute on function public.expire_moamoa_order_reservations() to postgres, service_role;

comment on function public.create_moamoa_order(text,jsonb,jsonb,uuid)
  is 'Atomic idempotent MOAMOA order creation with a 15-minute stock reservation; service_role only.';
comment on function public.expire_moamoa_order_reservations()
  is 'Release stock for unpaid MOAMOA orders after their reservation expires.';

create or replace function public.cancel_moamoa_order(
  p_order_id uuid,
  p_user_id uuid default null
) returns jsonb
language plpgsql
security invoker
set search_path = pg_catalog, public
as $$
declare
  v_order public.moamoa_orders%rowtype;
  v_item jsonb;
begin
  select * into v_order from public.moamoa_orders where id=p_order_id for update;
  if not found then
    raise exception '주문을 찾을 수 없습니다.' using errcode='P0002';
  end if;
  if p_user_id is not null and v_order.user_id is distinct from p_user_id then
    raise exception '본인 주문만 취소할 수 있습니다.' using errcode='42501';
  end if;
  if v_order.status <> 'pending_payment' then
    raise exception '결제 대기 상태의 주문만 취소할 수 있습니다.' using errcode='P0001';
  end if;
  if v_order.payment_status not in ('unverified','pending') then
    raise exception '결제 승인 확인 중인 주문은 지금 취소할 수 없습니다.' using errcode='P0001';
  end if;
  update public.moamoa_orders
    set status='cancelled',payment_status='cancelled',updated_at=now(),
        admin_note=case when p_user_id is null
          then concat_ws(E'\\n',nullif(admin_note,''),'관리자 취소')
          else admin_note end
    where id=p_order_id;
  for v_item in select value from jsonb_array_elements(v_order.items)
  loop
    update public.moamoa_products
      set stock_quantity=stock_quantity+(v_item->>'quantity')::integer,updated_at=now()
      where id=(v_item->>'product_id')::uuid
          and coalesce(v_item->>'fulfillment_mode','stocked')='stocked';
  end loop;
  return jsonb_build_object('cancelled',true,'id',v_order.id,'order_number',v_order.order_number);
end;
$$;
revoke all on function public.cancel_moamoa_order(uuid,uuid) from public, anon, authenticated;
grant execute on function public.cancel_moamoa_order(uuid,uuid) to service_role;
comment on function public.cancel_moamoa_order(uuid,uuid)
  is 'Cancel an unpaid MOAMOA order and restore reserved inventory atomically.';
