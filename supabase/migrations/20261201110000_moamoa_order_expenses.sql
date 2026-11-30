-- MOAMOA per-order actual operating expenses.
-- Costs are entered by authorized managers; no assumed PG or shipping rate is applied.
create table if not exists public.moamoa_order_expenses (
  order_id uuid primary key references public.moamoa_orders(id) on delete cascade,
  shipping_cost_krw bigint not null default 0 check (shipping_cost_krw >= 0),
  payment_fee_krw bigint not null default 0 check (payment_fee_krw >= 0),
  other_cost_krw bigint not null default 0 check (other_cost_krw >= 0),
  note text not null default '' check (char_length(note) <= 1000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists moamoa_order_expenses_updated_idx on public.moamoa_order_expenses(updated_at desc);
alter table public.moamoa_order_expenses enable row level security;
revoke all on public.moamoa_order_expenses from public, anon, authenticated;
grant all on public.moamoa_order_expenses to service_role;
comment on table public.moamoa_order_expenses is 'Admin-entered actual shipping, payment processing, and other order-level costs; never exposed to customers.';
