-- Track supplier API onboarding without storing credentials in the database.
alter table public.moamoa_suppliers
  add column if not exists integration_status text not null default 'not_started';

alter table public.moamoa_suppliers
  drop constraint if exists moamoa_suppliers_integration_status_check;

alter table public.moamoa_suppliers
  add constraint moamoa_suppliers_integration_status_check
  check (integration_status in (
    'not_started',
    'applied',
    'approved_dev',
    'mapping',
    'test_passed',
    'production_approved'
  ));

comment on column public.moamoa_suppliers.integration_status is
  'Supplier API onboarding stage only; credentials are stored as Supabase Edge Function secrets, never here.';
