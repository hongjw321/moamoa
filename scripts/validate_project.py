shared_css = (ROOT / "styles.css").read_text(encoding="utf-8")
for required in (":focus-visible", "prefers-reduced-motion: reduce", "touch-action:manipulation"):
    if required not in shared_css:
        fail(f"styles.css: shared accessibility rule is missing: {required}")

# The homepage must respect operating-system reduced-motion preferences.
home_css = (ROOT / "home.css").read_text(encoding="utf-8")
index_html = (ROOT / "index.html").read_text(encoding="utf-8")
if "prefers-reduced-motion: reduce" not in home_css:
    fail("home.css: reduced-motion accessibility support is required.")
if "body.home-page .moamoa-top::before" in home_css and "background:#ffffffdf" in home_css:
    fail("home.css: desktop header must not add the non-reference translucent white band.")
if not re.search(r'href="home[.]css[?]v=[^"]+"', index_html):
    fail("index.html: homepage stylesheet must use a cache-busted version.")

# Homepage popularity must use the privacy-preserving server aggregate and current character catalogue.
popularity_migration = ROOT / "supabase" / "migrations" / "20261228190000_moamoa_public_character_popularity.sql"
if not popularity_migration.is_file():
    fail("Public character popularity migration is missing.")
else:
    popularity_sql = popularity_migration.read_text(encoding="utf-8").lower()
    for required in ("get_character_popularity", "security definer", "select distinct ud.user_id", "revoke all on function", "grant execute on function public.get_character_popularity() to anon, authenticated"):
        if required not in popularity_sql:
            fail(f"Popularity migration is missing security or aggregation requirement: {required}")
if "window.MOAMOA_CHARACTER_CATALOG" not in app_js:
    fail("app.js must expose the current in-memory character catalogue for homepage ranking labels and artwork.")
ranking_script = ROOT / "home-ranking.js"
if not ranking_script.is_file():
    fail("Homepage live popularity ranking script is missing.")
else:
    ranking_source = ranking_script.read_text(encoding="utf-8")
    for required in ('rpc("get_character_popularity")', "owner_count", "moamoa:site-design-applied", "moamoa:cloud-ready"):
        if required not in ranking_source:
            fail(f"Homepage popularity ranking is missing: {required}")
if 'home-ranking.js?v=20261228d' not in index_html or '"./home-ranking.js"' not in sw:
    fail("Homepage popularity script must be loaded and included in the offline app shell.")
if 'grid.classList.add("rank-ready")' not in ranking_source or 'grid.classList.add("rank-ready")' not in ranking_source[ranking_source.find("catch(error)"):] :
    fail("Homepage ranking must reveal artwork only after live data or fallback resolution.")
if '.home-card-rank:not(.rank-ready) .rank-art img[src^="assets/"]' not in home_css:
    fail("Homepage must hide starter SVG ranking artwork before live ranking resolves.")

announcement_source = (ROOT / "announcements.js").read_text(encoding="utf-8")
for required in ("character_news", "home-card-new", "image_url", "announcement_type", "publish_at", "show_teaser", "new_until", "출시 예정"):
    if required not in announcement_source: fail(f"Character launch news rendering is missing: {required}")
manager_source = (ROOT / "manager" / "main.py").read_text(encoding="utf-8")
if 'self.announcement_type=QComboBox()' not in manager_source or 'self.announcement_character=QComboBox()' not in manager_source or 'def upload_announcement_art(self):' not in manager_source or 'self.announcement_schedule_enabled=QCheckBox' not in manager_source or 'self.announcement_teaser=QCheckBox' not in manager_source:
    fail("Manager must provide announcement type and linked character controls.")
schedule_migration = ROOT / "supabase" / "migrations" / "20261228210000_announcement_scheduling_and_teasers.sql"
if not schedule_migration.exists():
    fail("Announcement scheduling migration is missing.")