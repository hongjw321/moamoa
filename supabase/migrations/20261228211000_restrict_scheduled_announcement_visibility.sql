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
