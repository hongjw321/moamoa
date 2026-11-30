-- MOAMOA foreign-key indexes for fulfillment administration.
-- These indexes keep product/supplier joins and parent-row maintenance efficient.
create index if not exists moamoa_fulfillment_jobs_product_id_idx
  on public.moamoa_fulfillment_jobs (product_id);

create index if not exists moamoa_products_supplier_id_idx
  on public.moamoa_products (supplier_id);
