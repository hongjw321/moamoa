create or replace function public.guard_moamoa_fulfillment_payment_changes()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  if exists (
    select 1 from public.moamoa_supplier_payments
    where fulfillment_job_id = old.id
  ) then
    if new.status = 'cancelled' and old.status <> 'cancelled' then
      raise exception '실제 지급 기록이 있는 제작 작업은 취소할 수 없습니다.';
    end if;
    if new.supplier_id is distinct from old.supplier_id then
      raise exception '실제 지급 기록이 있는 제작 작업의 업체를 변경할 수 없습니다.';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists moamoa_guard_supplier_payment_changes on public.moamoa_fulfillment_jobs;
create trigger moamoa_guard_supplier_payment_changes
before update of status, supplier_id on public.moamoa_fulfillment_jobs
for each row execute function public.guard_moamoa_fulfillment_payment_changes();
