-- MOAMOA 판매 운영 기반: 상품/재고 및 주문 관리
-- Supabase Dashboard > SQL Editor에서 실행하세요.
-- 결제 승인/취소는 PG 웹훅 연동 전까지 이 스키마만으로 처리되지 않습니다.

create table if not exists public.moamoa_products (
  id uuid primary key default gen_random_uuid(),
  sku text not null unique,
  name text not null,
  description text not null default '',
  price_krw bigint not null check (price_krw >= 0),
  stock_quantity integer not null default 0 check (stock_quantity >= 0),
  image_url text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists moamoa_products_active_updated_idx
  on public.moamoa_products(is_active, updated_at desc);
alter table public.moamoa_products enable row level security;
drop policy if exists "Public can read active MOAMOA products" on public.moamoa_products;
create policy "Public can read active MOAMOA products"
  on public.moamoa_products for select to anon, authenticated
  using (is_active = true);
grant select on public.moamoa_products to anon, authenticated;
grant all on public.moamoa_products to service_role;

create table if not exists public.moamoa_orders (
  id uuid primary key default gen_random_uuid(),
  order_number text not null unique,
  user_id uuid references auth.users(id) on delete set null,
  customer_name text not null,
  customer_email text not null,
  customer_phone text not null default '',
  shipping_postcode text not null default '',
  shipping_address text not null,
  shipping_address_detail text not null default '',
  items jsonb not null default '[]'::jsonb check (jsonb_typeof(items) = 'array'),
  total_amount_krw bigint not null check (total_amount_krw >= 0),
  status text not null default 'pending_payment'
    check (status in ('pending_payment','paid','preparing','shipped','delivered','cancelled','refunded')),
  payment_provider text not null default '',
  payment_status text not null default 'unverified'
    check (payment_status in ('unverified','pending','paid','failed','cancelled','refunded')),
  payment_transaction_id text not null default '',
  tracking_company text not null default '',
  tracking_number text not null default '',
  customer_note text not null default '',
  admin_note text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists moamoa_orders_created_idx on public.moamoa_orders(created_at desc);
create index if not exists moamoa_orders_status_idx on public.moamoa_orders(status, created_at desc);
create index if not exists moamoa_orders_user_idx on public.moamoa_orders(user_id, created_at desc);
alter table public.moamoa_orders enable row level security;
revoke all on public.moamoa_orders from anon, authenticated;
grant all on public.moamoa_orders to service_role;

comment on table public.moamoa_products is 'MOAMOA 상품 카탈로그 및 재고. 결제 처리와 독립.';
comment on table public.moamoa_orders is 'MOAMOA 주문 원장. service_role Edge Function만 접근.';

-- Public read-only product image bucket. Uploads are performed only by the
-- authenticated admin-users Edge Function using the server-side service role.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'moamoa-product-images',
  'moamoa-product-images',
  true,
  3145728,
  array['image/jpeg','image/png','image/webp']
)
on conflict (id) do update set
  public = excluded.public,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;
