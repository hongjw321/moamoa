create table if not exists public.moamoa_site_settings (
  setting_key text primary key,
  settings jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  updated_by uuid null
);

alter table public.moamoa_site_settings enable row level security;

drop policy if exists "Public can read published MOAMOA site design" on public.moamoa_site_settings;
create policy "Public can read published MOAMOA site design"
on public.moamoa_site_settings for select to anon, authenticated
using (setting_key = 'homepage');

grant select on public.moamoa_site_settings to anon, authenticated;

insert into public.moamoa_site_settings(setting_key,settings)
values ('homepage','{"version":1,"theme":{"background":"#fff8fb","accent":"#e66d98","text":"#79465d"},"hero":{"eyebrow":"♥ 귀여움이 가득한 특별한 세상! ♥","title":"모아모아와 함께하는\n행복한 캐릭터 수집!","subtitle":"지금 바로, 귀여운 친구들을 만나보세요!","button_label":"무료 체험 뽑기","button_url":"gacha.html","image_url":""},"sections":{"quick_links":{"visible":true,"title":"바로가기","sort":10},"intro":{"visible":true,"title":"열세 친구의 세계","sort":20},"showcase":{"visible":true,"title":"캐릭터 소식","sort":30},"products":{"visible":true,"title":"추천 아이템","sort":40},"daily":{"visible":true,"title":"오늘의 작은 행운","sort":50},"promotions":{"visible":true,"title":"지금 진행 중인 혜택","sort":60}}}'::jsonb)
on conflict(setting_key) do nothing;
