-- MOAMOA supplier-made-to-order fulfillment foundation.
-- New products are produced by an external supplier after payment; MOAMOA does not hold stock.
-- Legacy order snapshots without fulfillment_mode retain their old stock-release behavior.

create table if not exists public.moamoa_suppliers (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  contact_name text not null default '',
  email text not null default '',
  phone text not null default '',
  website text not null default '',
  order_method text not null default 'manual' check (order_method in ('manual','email','portal','api')),
  production_lead_days integer not null default 5 check (production_lead_days between 0 and 365),
  shipping_lead_days integer not null default 3 check (shipping_lead_days between 0 and 90),
  is_active boolean not null default true,
  notes text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
alter table public.moamoa_suppliers enable row level security;
revoke all on public.moamoa_suppliers from public, anon, authenticated;
grant all on public.moamoa_suppliers to service_role;

alter table public.moamoa_products
  add column if not exists fulfillment_mode text not null default 'made_to_order'
    check (fulfillment_mode in ('made_to_order','stocked')),
  add column if not exists supplier_id uuid references public.moamoa_suppliers(id) on delete set null,
  add column if not exists supplier_sku text not null default '',
  add column if not exists supplier_cost_krw bigint not null default 0 check (supplier_cost_krw >= 0);
comment on column public.moamoa_products.fulfillment_mode is 'made_to_order: supplier produces and ships after each paid order; stocked is legacy opt-in only.';
comment on column public.moamoa_products.supplier_cost_krw is 'Supplier unit cost used for margin reporting; never exposed to storefront customers.';

create table if not exists public.moamoa_fulfillment_jobs (
  id uuid primary key default gen_random_uuid(),
  order_id uuid not null references public.moamoa_orders(id) on delete restrict,
  product_id uuid references public.moamoa_products(id) on delete set null,
  supplier_id uuid references public.moamoa_suppliers(id) on delete set null,
  product_name text not null,
  supplier_sku text not null default '',
  quantity integer not null check (quantity > 0),
  supplier_unit_cost_krw bigint not null default 0 check (supplier_unit_cost_krw >= 0),
  status text not null default 'needs_supplier'
    check (status in ('needs_supplier','awaiting_supplier','submitted','accepted','producing','ready_to_ship','shipped','delivered','issue','cancelled')),
  supplier_order_reference text not null default '',
  tracking_company text not null default '',
  tracking_number text not null default '',
  submitted_at timestamptz,
  shipped_at timestamptz,
  delivered_at timestamptz,
  last_error text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(order_id, product_id)
);
create index if not exists moamoa_fulfillment_jobs_status_created_idx on public.moamoa_fulfillment_jobs(status, created_at desc);
create index if not exists moamoa_fulfillment_jobs_supplier_status_idx on public.moamoa_fulfillment_jobs(supplier_id, status, created_at desc);
alter table public.moamoa_fulfillment_jobs enable row level security;
revoke all on public.moamoa_fulfillment_jobs from public, anon, authenticated;
grant all on public.moamoa_fulfillment_jobs to service_role;

create table if not exists public.moamoa_fulfillment_events (
  id uuid primary key default gen_random_uuid(),
  fulfillment_job_id uuid not null references public.moamoa_fulfillment_jobs(id) on delete cascade,
  event_type text not null,
  message text not null default '',
  metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(metadata) = 'object'),
  created_at timestamptz not null default now()
);
create index if not exists moamoa_fulfillment_events_job_created_idx on public.moamoa_fulfillment_events(fulfillment_job_id, created_at desc);
alter table public.moamoa_fulfillment_events enable row level security;
revoke all on public.moamoa_fulfillment_events from public, anon, authenticated;
grant all on public.moamoa_fulfillment_events to service_role;

-- Preserve the current coupon, price snapshot, and idempotency logic; only change stock handling.
do $$
declare v_def text; v_new text;
begin
  select pg_get_functiondef('public.create_moamoa_order(text,jsonb,jsonb,uuid,text)'::regprocedure) into v_def;
  v_new := replace(v_def, 'if v_product.stock_quantity<v_qty then',
    'if v_product.fulfillment_mode=''stocked'' and v_product.stock_quantity<v_qty then');
  if v_new = v_def then raise exception 'Could not patch stock validation in create_moamoa_order.'; end if;
  v_def := v_new;
  v_new := replace(v_def,
    'update public.moamoa_products set stock_quantity=stock_quantity-v_qty,updated_at=now() where id=v_product_id;',
    'if v_product.fulfillment_mode=''stocked'' then update public.moamoa_products set stock_quantity=stock_quantity-v_qty,updated_at=now() where id=v_product_id; end if;');
  if v_new = v_def then raise exception 'Could not patch stock decrement in create_moamoa_order.'; end if;
  v_def := v_new;
  v_new := replace(v_def, '''sku'',v_product.sku,''name''',
    '''sku'',v_product.sku,''fulfillment_mode'',v_product.fulfillment_mode,''supplier_id'',v_product.supplier_id,''supplier_sku'',v_product.supplier_sku,''supplier_cost_krw'',v_product.supplier_cost_krw,''name''');
  if v_new = v_def then raise exception 'Could not add supplier snapshot fields to create_moamoa_order.'; end if;
  execute v_new;
end $$;

-- Old order snapshots have no fulfillment_mode and continue restoring old reserved stock.
do $$
declare v_signature regprocedure; v_def text; v_new text;
begin
  foreach v_signature in array array[
    'public.cancel_moamoa_order(uuid,uuid)'::regprocedure,
    'public.expire_moamoa_order_reservations()'::regprocedure
  ] loop
    select pg_get_functiondef(v_signature::oid) into v_def;
    v_new := replace(v_def,
      'where id=(v_item->>''product_id'')::uuid;',
      'where id=(v_item->>''product_id'')::uuid and coalesce(v_item->>''fulfillment_mode'',''stocked'')=''stocked'';');
    if v_new = v_def then raise exception 'Could not patch stock restoration in %.', v_signature; end if;
    execute v_new;
  end loop;
end $$;

create or replace function public.enqueue_moamoa_supplier_fulfillment()
returns trigger language plpgsql set search_path = pg_catalog, public
as $$
declare v_item jsonb; v_job_id uuid; v_supplier_id uuid;
begin
  if new.payment_status = 'paid' and old.payment_status is distinct from 'paid' then
    for v_item in select value from jsonb_array_elements(new.items) loop
      v_supplier_id := nullif(v_item->>'supplier_id','')::uuid;
      insert into public.moamoa_fulfillment_jobs (
        order_id, product_id, supplier_id, product_name, supplier_sku,
        quantity, supplier_unit_cost_krw, status
      ) values (
        new.id, nullif(v_item->>'product_id','')::uuid, v_supplier_id,
        coalesce(v_item->>'name','상품'), coalesce(v_item->>'supplier_sku',''),
        greatest(1,coalesce((v_item->>'quantity')::integer,1)),
        greatest(0,coalesce((v_item->>'supplier_cost_krw')::bigint,0)),
        case when v_supplier_id is null then 'needs_supplier' else 'awaiting_supplier' end
      )
      on conflict (order_id, product_id) do nothing
      returning id into v_job_id;
      if v_job_id is not null then
        insert into public.moamoa_fulfillment_events(fulfillment_job_id,event_type,message)
        values (v_job_id,'queued',case when v_supplier_id is null
          then '결제 완료: 제작업체 미지정으로 업체 연결 대기'
          else '결제 완료: 외부 제작업체 발주 대기' end);
      end if;
      v_job_id := null;
    end loop;
  end if;
  return new;
end;
$$;
drop trigger if exists moamoa_orders_enqueue_supplier_fulfillment on public.moamoa_orders;
create trigger moamoa_orders_enqueue_supplier_fulfillment
after update of payment_status on public.moamoa_orders
for each row execute function public.enqueue_moamoa_supplier_fulfillment();

comment on table public.moamoa_fulfillment_jobs is 'Supplier-side make-to-order production and direct-to-customer fulfillment queue. No MOAMOA warehouse inventory.';
comment on table public.moamoa_fulfillment_events is 'Append-only operational history for supplier production and direct shipment jobs.';
