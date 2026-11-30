-- MOAMOA product catalogue metadata. Applied to the connected Supabase project on 2026-12-01.
alter table public.moamoa_products
  add column if not exists category text not null default '기타',
  add column if not exists gallery_urls jsonb not null default '[]'::jsonb,
  add column if not exists option_groups jsonb not null default '[]'::jsonb;
do $$
begin
  if not exists (select 1 from pg_constraint where conrelid='public.moamoa_products'::regclass and conname='moamoa_products_category_length_check') then
    alter table public.moamoa_products add constraint moamoa_products_category_length_check check (char_length(category) between 1 and 50);
  end if;
  if not exists (select 1 from pg_constraint where conrelid='public.moamoa_products'::regclass and conname='moamoa_products_gallery_array_check') then
    alter table public.moamoa_products add constraint moamoa_products_gallery_array_check check (jsonb_typeof(gallery_urls)='array' and jsonb_array_length(gallery_urls)<=8);
  end if;
  if not exists (select 1 from pg_constraint where conrelid='public.moamoa_products'::regclass and conname='moamoa_products_option_groups_array_check') then
    alter table public.moamoa_products add constraint moamoa_products_option_groups_array_check check (jsonb_typeof(option_groups)='array' and jsonb_array_length(option_groups)<=8);
  end if;
end $$;
create index if not exists moamoa_products_category_active_updated_idx
  on public.moamoa_products(category, updated_at desc) where is_active=true;
