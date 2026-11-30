create table if not exists public.moamoa_coupons (
  id uuid primary key default gen_random_uuid(), code text not null unique, description text not null default '',
  discount_type text not null check (discount_type in ('percent','fixed')),
  discount_value integer not null check (discount_value > 0 and (discount_type <> 'percent' or discount_value <= 100)),
  min_order_amount bigint not null default 0 check (min_order_amount >= 0),
  max_discount_amount bigint null check (max_discount_amount is null or max_discount_amount >= 0),
  usage_limit integer null check (usage_limit is null or usage_limit >= 1),
  usage_count integer not null default 0 check (usage_count >= 0),
  starts_at timestamptz not null default now(), ends_at timestamptz null, is_active boolean not null default true,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  constraint moamoa_coupons_code_format check (code ~ '^[A-Z0-9][A-Z0-9_-]{2,39}$'),
  constraint moamoa_coupons_date_range check (ends_at is null or ends_at > starts_at)
);
create table if not exists public.moamoa_promotions (
  id uuid primary key default gen_random_uuid(), title text not null check (char_length(title) between 1 and 120),
  subtitle text not null default '', description text not null default '', image_url text not null default '',
  cta_label text not null default '', cta_url text not null default '', starts_at timestamptz not null default now(),
  ends_at timestamptz null, is_active boolean not null default false, sort_order integer not null default 0,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  constraint moamoa_promotions_date_range check (ends_at is null or ends_at > starts_at),
  constraint moamoa_promotions_image_url_https check (image_url = '' or image_url ~* '^https://'),
  constraint moamoa_promotions_cta_url_https check (cta_url = '' or cta_url ~* '^https://')
);
create index if not exists moamoa_coupons_active_dates_idx on public.moamoa_coupons (is_active, starts_at, ends_at);
create index if not exists moamoa_promotions_active_order_idx on public.moamoa_promotions (is_active, sort_order, starts_at, ends_at);
alter table public.moamoa_coupons enable row level security;
alter table public.moamoa_promotions enable row level security;
revoke all on table public.moamoa_coupons from anon, authenticated;
revoke all on table public.moamoa_promotions from anon, authenticated;
grant all on table public.moamoa_coupons to service_role;
grant all on table public.moamoa_promotions to service_role;
