alter table public.announcements
  add column if not exists publish_at timestamptz,
  add column if not exists show_teaser boolean not null default false,
  add column if not exists new_until timestamptz;

comment on column public.announcements.publish_at is 'Scheduled public release timestamp; null means immediate publication.';
comment on column public.announcements.show_teaser is 'Allows a scheduled character news item to appear publicly as an upcoming release before publish_at.';
comment on column public.announcements.new_until is 'Timestamp after which the homepage NEW badge is hidden.';

alter table public.announcements enable row level security;
drop policy if exists "Public can read published announcements" on public.announcements;
drop policy if exists announcements_public_read on public.announcements;
create policy announcements_public_read
  on public.announcements
  for select
  to anon, authenticated
  using (
    is_published = true
    and (
      publish_at is null
      or publish_at <= now()
      or (show_teaser = true and announcement_type = 'character_news')
    )
  );

create index if not exists announcements_public_schedule_idx
  on public.announcements (publish_at)
  where is_published = true;
