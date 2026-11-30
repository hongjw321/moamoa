alter table public.moamoa_suppliers
  add column if not exists settlement_terms_days integer not null default 0
  check (settlement_terms_days between 0 and 365);
comment on column public.moamoa_suppliers.settlement_terms_days is
  'Number of calendar days after supplier order submission when payment is due; 0 means unset.';
