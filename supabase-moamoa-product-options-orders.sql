-- MOAMOA order option validation and price snapshot.
-- This function validates selected options against the current product catalogue,
-- computes option surcharges server-side, and snapshots the final values per order.
CREATE OR REPLACE FUNCTION public.create_moamoa_order(p_idempotency_key text, p_customer jsonb, p_items jsonb, p_user_id uuid, p_coupon_code text)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public'
AS $function$
declare
  v_existing public.moamoa_orders%rowtype; v_item jsonb; v_product public.moamoa_products%rowtype;
  v_product_id uuid; v_qty integer; v_subtotal bigint:=0; v_discount bigint:=0; v_total bigint:=0;
  v_snapshot jsonb:='[]'::jsonb; v_order_id uuid; v_order_number text;
  v_expires timestamptz:=now()+interval '15 minutes'; v_coupon public.moamoa_coupons%rowtype;
  v_coupon_code text:=nullif(upper(trim(coalesce(p_coupon_code,''))),''); v_reserved integer:=0; v_member_tier text; v_option_group jsonb; v_option_choice jsonb; v_selected jsonb; v_option_snapshot jsonb; v_option_delta bigint; v_unit_price bigint; v_group_name text; v_choice_name text; v_selected_groups text[];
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
  if (select count(*) from (select e->>'product_id',coalesce(e->'options','[]'::jsonb) from jsonb_array_elements(p_items) e group by 1,2) d)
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
    v_product_id:=(v_item->>'product_id')::uuid;
    v_qty:=(v_item->>'quantity')::integer;
    select * into v_product from public.moamoa_products where id=v_product_id for update;
    if not found or v_product.is_active is distinct from true then
      raise exception '판매 중이 아니거나 존재하지 않는 상품이 포함되어 있습니다.' using errcode='P0001';
    end if;
    if v_product.fulfillment_mode='stocked' and v_product.stock_quantity<v_qty then
      raise exception '상품 "%"의 재고가 부족합니다. 현재 재고: %',v_product.name,v_product.stock_quantity using errcode='P0001';
    end if;
    if v_product.fulfillment_mode='stocked' then
      update public.moamoa_products set stock_quantity=stock_quantity-v_qty,updated_at=now() where id=v_product_id;
    end if;
    v_selected:=coalesce(v_item->'options','[]'::jsonb);
    if jsonb_typeof(v_selected)<>'array' or jsonb_array_length(v_selected)>8 then
      raise exception '상품 옵션 정보가 올바르지 않습니다.' using errcode='22023';
    end if;
    v_option_snapshot:='[]'::jsonb;
    v_option_delta:=0;
    v_selected_groups:=array[]::text[];
    for v_option_choice in select value from jsonb_array_elements(v_selected) loop
      v_group_name:=trim(coalesce(v_option_choice->>'group_name',''));
      v_choice_name:=trim(coalesce(v_option_choice->>'choice_name',''));
      if v_group_name='' or v_choice_name='' or length(v_group_name)>30 or length(v_choice_name)>40
         or v_group_name=any(v_selected_groups) then
        raise exception '상품 옵션 선택이 중복되었거나 올바르지 않습니다.' using errcode='22023';
      end if;
      select value into v_option_group
        from jsonb_array_elements(coalesce(v_product.option_groups,'[]'::jsonb)) g(value)
        where value->>'name'=v_group_name;
      if not found then raise exception '상품에 존재하지 않는 옵션입니다: %',v_group_name using errcode='22023'; end if;
      select value into v_option_choice
        from jsonb_array_elements(coalesce(v_option_group->'choices','[]'::jsonb)) c(value)
        where value->>'name'=v_choice_name;
      if not found then raise exception '선택할 수 없는 상품 옵션입니다: %',v_choice_name using errcode='22023'; end if;
      v_option_delta:=v_option_delta+coalesce((v_option_choice->>'price_delta_krw')::bigint,0);
      v_selected_groups:=array_append(v_selected_groups,v_group_name);
      v_option_snapshot:=v_option_snapshot||jsonb_build_array(jsonb_build_object(
        'group_name',v_group_name,'choice_name',v_choice_name,
        'price_delta_krw',coalesce((v_option_choice->>'price_delta_krw')::bigint,0)));
    end loop;
    for v_option_group in select value from jsonb_array_elements(coalesce(v_product.option_groups,'[]'::jsonb)) g(value) loop
      if coalesce((v_option_group->>'required')::boolean,false)
         and not ((v_option_group->>'name')=any(v_selected_groups)) then
        raise exception '필수 옵션을 선택해 주세요: %',v_option_group->>'name' using errcode='22023';
      end if;
    end loop;
    v_unit_price:=v_product.price_krw+v_option_delta;
    v_subtotal:=v_subtotal+(v_unit_price*v_qty);
    v_snapshot:=v_snapshot||jsonb_build_array(jsonb_build_object(
      'product_id',v_product.id,'sku',v_product.sku,'fulfillment_mode',v_product.fulfillment_mode,
      'supplier_id',v_product.supplier_id,'supplier_sku',v_product.supplier_sku,
      'supplier_cost_krw',v_product.supplier_cost_krw,'name',v_product.name,
      'image_url',v_product.image_url,'base_unit_price_krw',v_product.price_krw,
      'option_price_delta_krw',v_option_delta,'options',v_option_snapshot,
      'unit_price_krw',v_unit_price,'quantity',v_qty,'line_total_krw',v_unit_price*v_qty));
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
$function$
;
