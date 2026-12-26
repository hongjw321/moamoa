-- MOAMOA coupon purchase-frequency targeting.
-- All segment checks are lifetime counts of confirmed member orders.
alter table public.moamoa_coupons
  add column if not exists target_purchase_segment text not null default 'all';

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid='public.moamoa_coupons'::regclass
      and conname='moamoa_coupons_target_purchase_segment_check'
  ) then
    alter table public.moamoa_coupons
      add constraint moamoa_coupons_target_purchase_segment_check
      check (target_purchase_segment in ('all','new_customer','first_purchase','repeat','loyal','vip'));
  end if;
end $$;

create or replace function public.moamoa_coupon_purchase_segment_allowed(
  p_user_id uuid,
  p_segment text
) returns boolean
language plpgsql stable
set search_path=pg_catalog,public
as $$
declare v_purchase_count integer:=0;
begin
  if p_segment='all' then return true; end if;
  if p_user_id is null then return false; end if;
  select count(*)::integer into v_purchase_count
  from public.moamoa_orders
  where user_id=p_user_id
    and status in ('paid','preparing','shipped','delivered');
  return case p_segment
    when 'new_customer' then v_purchase_count=0
    when 'first_purchase' then v_purchase_count=1
    when 'repeat' then v_purchase_count between 2 and 4
    when 'loyal' then v_purchase_count between 5 and 9
    when 'vip' then v_purchase_count>=10
    else false
  end;
end;
$$;

create or replace function public.guard_moamoa_coupon_purchase_segment()
returns trigger
language plpgsql
set search_path=pg_catalog,public
as $$
declare v_segment text;
begin
  if new.coupon_id is null then return new; end if;
  select target_purchase_segment into v_segment
  from public.moamoa_coupons where id=new.coupon_id;
  if not found then
    raise exception '쿠폰 정보를 찾을 수 없습니다.' using errcode='P0001';
  end if;
  if not public.moamoa_coupon_purchase_segment_allowed(new.user_id,v_segment) then
    raise exception '이 쿠폰은 선택한 구매 횟수 구간 회원 전용입니다.' using errcode='P0001';
  end if;
  return new;
end;
$$;

drop trigger if exists moamoa_order_coupon_purchase_segment_guard on public.moamoa_orders;
create trigger moamoa_order_coupon_purchase_segment_guard
before insert on public.moamoa_orders
for each row
when (new.coupon_id is not null)
execute function public.guard_moamoa_coupon_purchase_segment();

create or replace function public.preview_moamoa_coupon(
  p_code text,
  p_user_id uuid,
  p_subtotal bigint
) returns jsonb
language plpgsql
set search_path=pg_catalog,public
as $$
declare
  v_coupon public.moamoa_coupons%rowtype;
  v_reserved integer:=0;
  v_discount bigint:=0;
  v_member_tier text;
  v_purchase_count integer:=0;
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
  select count(*)::integer into v_purchase_count
  from public.moamoa_orders
  where user_id=p_user_id and status in ('paid','preparing','shipped','delivered');
  if not public.moamoa_coupon_purchase_segment_allowed(p_user_id,v_coupon.target_purchase_segment) then
    raise exception '이 쿠폰은 선택한 구매 횟수 구간 회원 전용입니다.' using errcode='P0001';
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
  else
    v_discount:=least(p_subtotal,v_coupon.discount_value::bigint);
  end if;
  v_discount:=greatest(0,least(v_discount,p_subtotal));
  return jsonb_build_object(
    'valid',true,'coupon_id',v_coupon.id,'code',v_coupon.code,
    'discount_type',v_coupon.discount_type,'discount_value',v_coupon.discount_value,
    'member_tier',v_member_tier,'purchase_count',v_purchase_count,
    'target_purchase_segment',v_coupon.target_purchase_segment,
    'subtotal_amount_krw',p_subtotal,'discount_amount_krw',v_discount,
    'total_amount_krw',p_subtotal-v_discount
  );
end;
$$;

revoke all on function public.moamoa_coupon_purchase_segment_allowed(uuid,text) from public,anon,authenticated;
grant execute on function public.moamoa_coupon_purchase_segment_allowed(uuid,text) to service_role;
revoke all on function public.preview_moamoa_coupon(text,uuid,bigint) from public,anon,authenticated;
grant execute on function public.preview_moamoa_coupon(text,uuid,bigint) to service_role;
revoke all on function public.guard_moamoa_coupon_purchase_segment() from public,anon,authenticated;
grant execute on function public.guard_moamoa_coupon_purchase_segment() to service_role;
