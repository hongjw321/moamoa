-- Supplier payment ledger. This records payments already made by the operator;
-- it never initiates bank transfers or supplier orders.
create table if not exists public.moamoa_supplier_payments (
  id uuid primary key default gen_random_uuid(),
  supplier_id uuid not null references public.moamoa_suppliers(id) on delete restrict,
  fulfillment_job_id uuid not null references public.moamoa_fulfillment_jobs(id) on delete restrict,
  amount_krw bigint not null check (amount_krw > 0 and amount_krw <= 2000000000),
  paid_at date not null,
  payment_reference text not null default '' check (char_length(payment_reference) <= 160),
  note text not null default '' check (char_length(note) <= 500),
  actor_email text not null default '' check (char_length(actor_email) <= 254),
  created_at timestamptz not null default now()
);
create index if not exists moamoa_supplier_payments_supplier_paid_idx
  on public.moamoa_supplier_payments(supplier_id, paid_at desc);
create index if not exists moamoa_supplier_payments_job_idx
  on public.moamoa_supplier_payments(fulfillment_job_id, paid_at desc);
alter table public.moamoa_supplier_payments enable row level security;
revoke all on public.moamoa_supplier_payments from public, anon, authenticated;
grant all on public.moamoa_supplier_payments to service_role;

create or replace function public.record_moamoa_supplier_payment(
  p_fulfillment_job_id uuid,
  p_amount_krw bigint,
  p_paid_at date,
  p_payment_reference text default '',
  p_note text default '',
  p_actor_email text default ''
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  job_row public.moamoa_fulfillment_jobs%rowtype;
  eligible_cost bigint;
  paid_total bigint;
  new_payment public.moamoa_supplier_payments%rowtype;
begin
  if p_amount_krw is null or p_amount_krw <= 0 or p_amount_krw > 2000000000 then
    raise exception '지급 금액은 1원 이상 2,000,000,000원 이하로 입력해 주세요.';
  end if;
  if p_paid_at is null then
    raise exception '실제 지급일을 입력해 주세요.';
  end if;

  select * into job_row
  from public.moamoa_fulfillment_jobs
  where id = p_fulfillment_job_id
  for update;

  if not found then raise exception '제작 작업을 찾을 수 없습니다.'; end if;
  if job_row.supplier_id is null then raise exception '제작업체가 지정되지 않은 작업입니다.'; end if;
  if job_row.status not in ('submitted','accepted','producing','ready_to_ship','shipped','delivered') then
    raise exception '업체 발주가 접수된 작업만 지급 등록할 수 있습니다.';
  end if;
  if coalesce(job_row.supplier_unit_cost_krw,0) <= 0 or coalesce(job_row.quantity,0) <= 0 then
    raise exception '제작 단가가 등록되지 않아 지급 예정액을 계산할 수 없습니다.';
  end if;

  eligible_cost := job_row.supplier_unit_cost_krw::bigint * job_row.quantity::bigint;
  select coalesce(sum(amount_krw),0) into paid_total
  from public.moamoa_supplier_payments
  where fulfillment_job_id = p_fulfillment_job_id;

  if p_amount_krw > eligible_cost - paid_total then
    raise exception '이번 지급액이 미지급 잔액을 초과합니다. 미지급 잔액: %원', greatest(eligible_cost-paid_total,0);
  end if;

  insert into public.moamoa_supplier_payments(
    supplier_id,fulfillment_job_id,amount_krw,paid_at,payment_reference,note,actor_email
  ) values (
    job_row.supplier_id,p_fulfillment_job_id,p_amount_krw,p_paid_at,
    left(coalesce(p_payment_reference,''),160),left(coalesce(p_note,''),500),left(coalesce(p_actor_email,''),254)
  ) returning * into new_payment;

  return jsonb_build_object(
    'payment_id',new_payment.id,
    'supplier_id',new_payment.supplier_id,
    'fulfillment_job_id',new_payment.fulfillment_job_id,
    'amount_krw',new_payment.amount_krw,
    'paid_at',new_payment.paid_at,
    'paid_total_krw',paid_total+new_payment.amount_krw,
    'remaining_krw',eligible_cost-paid_total-new_payment.amount_krw
  );
end;
$$;
revoke all on function public.record_moamoa_supplier_payment(uuid,bigint,date,text,text,text) from public, anon, authenticated;
grant execute on function public.record_moamoa_supplier_payment(uuid,bigint,date,text,text,text) to service_role;
