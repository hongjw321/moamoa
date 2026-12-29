create table if not exists public.moamoa_gacha_ticket_wallets (
  user_id uuid primary key references auth.users(id) on delete cascade,
  balance integer not null default 0 check (balance >= 0 and balance <= 2000000000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists public.moamoa_gacha_ticket_ledger (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  delta integer not null check (delta <> 0 and delta between -2000000000 and 2000000000),
  transaction_type text not null check (transaction_type in ('purchase','draw','refund','admin_adjustment')),
  reference_id text not null default '',
  idempotency_key text not null,
  metadata jsonb not null default '{}'::jsonb check (jsonb_typeof(metadata) = 'object'),
  created_at timestamptz not null default now(),
  unique(user_id, idempotency_key)
);
create table if not exists public.moamoa_paid_gacha_draws (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  character_id text not null references private.moamoa_character_catalog(character_id),
  ticket_ledger_id uuid not null unique references public.moamoa_gacha_ticket_ledger(id),
  created_at timestamptz not null default now()
);
create index if not exists moamoa_gacha_ticket_ledger_user_created_idx on public.moamoa_gacha_ticket_ledger(user_id, created_at desc);
create index if not exists moamoa_paid_gacha_draws_user_created_idx on public.moamoa_paid_gacha_draws(user_id, created_at desc);
alter table public.moamoa_gacha_ticket_wallets enable row level security;
alter table public.moamoa_gacha_ticket_ledger enable row level security;
alter table public.moamoa_paid_gacha_draws enable row level security;
drop policy if exists "Members can read own gacha ticket wallet" on public.moamoa_gacha_ticket_wallets;
create policy "Members can read own gacha ticket wallet" on public.moamoa_gacha_ticket_wallets for select to authenticated using (auth.uid() = user_id);
drop policy if exists "Members can read own gacha ticket ledger" on public.moamoa_gacha_ticket_ledger;
create policy "Members can read own gacha ticket ledger" on public.moamoa_gacha_ticket_ledger for select to authenticated using (auth.uid() = user_id);
drop policy if exists "Members can read own paid gacha draws" on public.moamoa_paid_gacha_draws;
create policy "Members can read own paid gacha draws" on public.moamoa_paid_gacha_draws for select to authenticated using (auth.uid() = user_id);
revoke insert, update, delete on public.moamoa_gacha_ticket_wallets from anon, authenticated;
revoke insert, update, delete on public.moamoa_gacha_ticket_ledger from anon, authenticated;
revoke insert, update, delete on public.moamoa_paid_gacha_draws from anon, authenticated;
create or replace function public.get_my_gacha_ticket_balance()
returns integer language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare v_user_id uuid := auth.uid(); v_balance integer;
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode = '28000'; end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values (v_user_id) on conflict (user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id = v_user_id;
  return coalesce(v_balance, 0);
end;
$function$;
create or replace function public.draw_paid_character(p_animal text default null)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public
as $function$
declare
  v_user_id uuid := auth.uid();
  v_balance integer;
  v_character text;
  v_ledger_id uuid := gen_random_uuid();
begin
  if v_user_id is null then raise exception '로그인이 필요합니다.' using errcode = '28000'; end if;
  if p_animal is not null and (char_length(btrim(p_animal)) < 1 or char_length(p_animal) > 40) then
    raise exception '선택할 수 없는 동물 도감입니다.' using errcode = '22023';
  end if;
  insert into public.moamoa_gacha_ticket_wallets(user_id) values (v_user_id) on conflict (user_id) do nothing;
  select balance into v_balance from public.moamoa_gacha_ticket_wallets where user_id = v_user_id for update;
  if coalesce(v_balance, 0) < 1 then raise exception '보유한 뽑기권이 없습니다. 먼저 충전해 주세요.' using errcode = 'P0001'; end if;
  select c.character_id into v_character
  from private.moamoa_character_catalog c
  where c.is_active and (p_animal is null or c.animal_group = p_animal)
    and not exists (
      select 1 from public.announcements a
      where a.character_id = c.character_id and a.announcement_type = 'character_news'
        and a.is_published = true and a.publish_at is not null and a.publish_at > now()
    )
  order by random() limit 1;
  if v_character is null then raise exception '현재 뽑을 수 있는 캐릭터가 없습니다.' using errcode = '55000'; end if;
  update public.moamoa_gacha_ticket_wallets set balance = balance - 1, updated_at = now()
  where user_id = v_user_id returning balance into v_balance;
  insert into public.moamoa_gacha_ticket_ledger(id,user_id,delta,transaction_type,reference_id,idempotency_key,metadata)
  values (v_ledger_id,v_user_id,-1,'draw',v_character,'draw:' || v_ledger_id::text,jsonb_build_object('character_id',v_character));
  insert into public.moamoa_paid_gacha_draws(user_id,character_id,ticket_ledger_id) values (v_user_id,v_character,v_ledger_id);
  return jsonb_build_object('ok',true,'character_id',v_character,'remaining_tickets',v_balance,'drawn_at',now());
end;
$function$;
revoke all on function public.get_my_gacha_ticket_balance() from public, anon;
grant execute on function public.get_my_gacha_ticket_balance() to authenticated;
revoke all on function public.draw_paid_character(text) from public, anon;
grant execute on function public.draw_paid_character(text) to authenticated;
