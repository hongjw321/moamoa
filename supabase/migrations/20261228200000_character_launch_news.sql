alter table public.announcements add column if not exists announcement_type text not null default 'notice', add column if not exists character_id text, add column if not exists image_url text;
alter table public.announcements drop constraint if exists announcements_announcement_type_check;
alter table public.announcements add constraint announcements_announcement_type_check check (announcement_type in ('notice','character_news'));
alter table public.announcements drop constraint if exists announcements_image_url_https_check;
alter table public.announcements add constraint announcements_image_url_https_check check (image_url is null or image_url = '' or image_url ~* '^https://');
create index if not exists announcements_public_character_news_idx on public.announcements (published_at desc) where is_published = true and announcement_type = 'character_news';
comment on column public.announcements.announcement_type is 'notice or character_news';
comment on column public.announcements.character_id is 'Optional character catalogue ID associated with a launch announcement';
comment on column public.announcements.image_url is 'Optional HTTPS artwork for a character launch announcement';