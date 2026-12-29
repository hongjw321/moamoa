#!/usr/bin/env python3
"""Static release checks for the MOAMOA website and installable app."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
ERRORS = []

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.local_refs = []
        self.primary_nav = []
        self.in_primary_nav = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav" and attrs.get("id") == "nav":
            self.in_primary_nav = True
        for key in ("src", "href"):
            value = attrs.get(key, "")
            if value and not value.startswith(("https://", "http://", "mailto:", "tel:", "data:", "#")):
                self.local_refs.append(value)
        if self.in_primary_nav and tag == "a":
            href = attrs.get("href", "")
            if href:
                self.primary_nav.append(href)

    def handle_endtag(self, tag):
        if tag == "nav" and self.in_primary_nav:
            self.in_primary_nav = False

def fail(message):
    ERRORS.append(message)

pages = sorted(ROOT.glob("*.html"))
for page in pages:
    parser = PageParser()
    parser.feed(page.read_text(encoding="utf-8"))
    for ref in parser.local_refs:
        target = ref.split("?", 1)[0].split("#", 1)[0]
        if target and not (page.parent / target).exists():
            fail(f"{page.name}: missing local asset {ref}")

# The homepage hero headline is configured as artwork-only; never ship a
# visible text fallback that can flash before the uploaded title image is ready.
home_html = (ROOT / "index.html").read_text(encoding="utf-8")
site_design_js = (ROOT / "site-design.js").read_text(encoding="utf-8")
if '<h1 class="moa-title-art-pending" aria-label="모아모아와 함께하는 행복한 캐릭터 수집"></h1>' not in home_html:
    fail("index.html: hero headline must start empty and hidden until title artwork loads.")
if "title.textContent=hero.title||\"\"" in site_design_js or "title.textContent=hero.title" in site_design_js:
    fail("site-design.js: hero title image failure must not restore the removed text headline.")
if "moa-title-art-pending" not in (ROOT / "home.css").read_text(encoding="utf-8"):
    fail("home.css: pending hero title artwork must remain hidden.")
if 'has-single-product' not in site_design_js or 'dataset.productCount' not in site_design_js:
    fail("site-design.js: homepage recommendations must adapt when only one live product is available.")
if "home-announcements" not in (ROOT / "home.css").read_text(encoding="utf-8") or "box-sizing:border-box!important" not in (ROOT / "home.css").read_text(encoding="utf-8"):
    fail("home.css: secondary homepage sections must use mobile border-box sizing.")

# The selected TOP 3 character owns its own catalogue artwork. Legacy per-rank
# uploads must not race and overwrite the character image after settings apply.
home_ranking_js = (ROOT / "home-ranking.js").read_text(encoding="utf-8")
if "rankArtwork" in home_ranking_js or "safeImage(character.image_url)||safeImage(character.img)" not in home_ranking_js:
    fail("home-ranking.js: TOP 3 artwork must come from the selected character record only.")
if '".rankitems > div:nth-child(1) img"' in site_design_js or '".rankitems > div:nth-child(2) img"' in site_design_js or '".rankitems > div:nth-child(3) img"' in site_design_js:
    fail("site-design.js: legacy per-rank image loader must not override selected character artwork.")
if "getSettings:()=>activeSiteSettings" not in site_design_js or "window.MOAMOA_SITE_DESIGN?.getSettings?.()" not in home_ranking_js:
    fail("Homepage ranking must recover settings even when the async settings event arrives before its script loads.")

# Core pages must share one consistent main navigation.
core_pages = ["index.html", "gacha.html", "collection.html", "character.html", "shop.html", "event.html"]
nav_signatures = {}
for name in core_pages:
    page = ROOT / name
    if not page.exists():
        fail(f"Missing core page: {name}")
        continue
    parser = PageParser()
    parser.feed(page.read_text(encoding="utf-8"))
    nav_signatures[name] = parser.primary_nav
expected = ["index.html", "gacha.html", "collection.html", "shop.html", "event.html"]
for name, nav in nav_signatures.items():
    if nav != expected:
        fail(f"{name}: primary navigation differs from expected order: {nav}")

manifest_path = ROOT / "manifest.webmanifest"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
for item in manifest.get("icons", []) + [
    icon for shortcut in manifest.get("shortcuts", [])
    for icon in shortcut.get("icons", [])
]:
    if not (ROOT / item["src"]).is_file():
        fail(f"Manifest icon missing: {item['src']}")
for shortcut in manifest.get("shortcuts", []):
    target = shortcut.get("url", "").split("?", 1)[0].lstrip("./")
    if target and not (ROOT / target).is_file():
        fail(f"Manifest shortcut target missing: {target}")

# Attendance persistence must accept YYYY-MM-DD values and use the same Seoul
# calendar day as the server-side attendance RPC.
app_js = (ROOT / "app.js").read_text(encoding="utf-8")
if r"/^\d{4}-\d{2}-\d{2}$/" not in app_js:
    fail("app.js: attendance date validation regex must match YYYY-MM-DD")
if "document.addEventListener('moamoa:cloud-ready'" not in app_js:
    fail("app.js: in-memory data must refresh after cloud account load")
if "document.addEventListener('moamoa:signed-out'" not in app_js:
    fail("app.js: in-memory account data must clear after sign-out")
if "timeZone:'Asia/Seoul'" not in app_js:
    fail("app.js: attendance calendar must use Asia/Seoul to match the server")
if r"/^\\\\d{4}-\\\\d{2}-\\\\d{2}$/" in app_js:
    fail("app.js: attendance regex contains escaped backslashes and rejects valid dates")

# Account deletion must be explicitly confirmed in the UI and authorized by the
# caller's own verified Supabase session in the Edge Function.
auth_html = (ROOT / "auth.html").read_text(encoding="utf-8")
auth_js = (ROOT / "auth-page.js").read_text(encoding="utf-8")
cloud_sync = (ROOT / "cloud-sync.js").read_text(encoding="utf-8")
if 'setMode("login")' not in auth_js:
    fail("auth-page.js: login mode must initialize on first page load so legacy passwords remain usable.")
if 'resetPasswordForEmail(email' not in auth_js or 'PASSWORD_RECOVERY' not in auth_js:
    fail("auth-page.js: password recovery email and recovery event handling must be present.")
if 'api.auth.updateUser({password})' not in auth_js or 'passwordConfirm' not in auth_js:
    fail("auth-page.js: password recovery must confirm and update the new password.")
if 'id="passwordConfirm"' not in auth_html or 'auth-page.js?v=20261130f' not in auth_html:
    fail("auth.html: password recovery confirmation input and cache-busted script must be present.")
if 'moamoa:password-recovery' not in cloud_sync or 'passwordRecovery=true' not in cloud_sync:
    fail("cloud-sync.js: recovery state must survive initial session synchronization.")
mypage_js = (ROOT / "mypage.js").read_text(encoding="utf-8")
if "signOut({scope:'local'})" not in mypage_js:
    fail("mypage.js: account deletion must clear the local auth session after server deletion.")
delete_fn_path = ROOT / "supabase" / "functions" / "delete-account" / "index.ts"
if 'id="deleteAccount"' not in auth_html:
    fail("auth.html: signed-in account panel must expose account deletion")
if 'api.functions.invoke("delete-account"' not in auth_js:
    fail("auth-page.js: account deletion must call the server function")
if 'confirmation:"DELETE_MY_ACCOUNT"' not in auth_js:
    fail("auth-page.js: account deletion must send the fixed confirmation token")
if not delete_fn_path.is_file():
    fail("delete-account Edge Function source is missing")
else:
    delete_fn = delete_fn_path.read_text(encoding="utf-8")
    for required in ("auth.getUser(token)", 'confirmation !== "DELETE_MY_ACCOUNT"', "admin.deleteUser(user.id)", "member_activity_logs", "update({ email: null })", "SUPABASE_SECRET_KEYS"):
        if required not in delete_fn:
            fail(f"delete-account Edge Function missing security check: {required}")
    if "SUPABASE_SERVICE_ROLE_KEY" not in delete_fn:
        fail("delete-account Edge Function must use server-side service role secret")
    if "SUPABASE_SERVICE_ROLE_KEY" in auth_js:
        fail("auth-page.js must never contain the service role secret name")

# Server-authoritative draw and attendance RPCs must be bound to auth.uid().
# Public API roles must not have table-wide truncate privileges.
deployment_guide = (ROOT / "SUPABASE-DEPLOYMENT.md").read_text(encoding="utf-8")
if "## 8. Data API 최소 권한 및 기본 권한" not in deployment_guide or "supabase_admin" not in deployment_guide:
    fail("Supabase deployment guide must document the least-privilege grants and internal-role default ACL limitation.")
server_validation_sql = (ROOT / "supabase-moamoa-server-validation.sql").read_text(encoding="utf-8")
if "revoke truncate on all tables in schema public from anon, authenticated" not in server_validation_sql.lower():
    fail("Server validation SQL must revoke TRUNCATE from anon and authenticated on all public tables.")
if "alter default privileges for role postgres in schema public" not in server_validation_sql.lower() or "revoke execute on functions from public, anon, authenticated" not in server_validation_sql.lower():
    fail("Server validation SQL must restrict future public-schema object grants for the postgres migration owner.")
if "revoke all on table" not in server_validation_sql.lower() or "grant select, insert, update on table public.user_data to authenticated" not in server_validation_sql.lower():
    fail("Server validation SQL must apply least-privilege grants to service-only tables and owner-scoped user_data.")

server_sql_path = ROOT / "supabase-moamoa-server-validation.sql"
if not server_sql_path.is_file():
    fail("Server validation SQL migration is missing")
else:
    server_sql = server_sql_path.read_text(encoding="utf-8")
    for function_name in ("draw_free_character", "claim_daily_attendance"):
        helper_name = "moamoa_" + function_name
        wrapper_matches = list(re.finditer(
            rf"create or replace function public\.{function_name}\(\)([\s\S]*?)\$function\$;",
            server_sql, re.IGNORECASE
        ))
        wrapper_match = wrapper_matches[-1] if wrapper_matches else None
        helper_match = re.search(
            rf"create or replace function private\.{helper_name}\(\)([\s\S]*?)\$function\$;",
            server_sql, re.IGNORECASE
        )
        if not wrapper_match or not helper_match:
            fail(f"Server RPC or private helper is missing: {function_name}")
            continue
        wrapper_body = wrapper_match.group(1).lower()
        helper_body = helper_match.group(1).lower()
        if "security invoker" not in wrapper_body or f"private.{helper_name}()" not in wrapper_body:
            fail(f"{function_name}: public RPC must be an invoker wrapper for its private helper")
        for required in ("security definer", "auth.uid()", "v_user_id is null"):
            if required not in helper_body:
                fail(f"{function_name}: private helper missing authorization guard {required}")
    if "time zone 'asia/seoul'" not in server_sql.lower():
        fail("Attendance RPC must use the Asia/Seoul calendar day")

# Reservation release must restore stock only for stocked items. Made-to-order
# orders do not decrement inventory and must never inflate it on cancel/expiry.
reservation_sql = (ROOT / "supabase-moamoa-order-reservations.sql").read_text(encoding="utf-8")
stock_restore_guard = "and coalesce(v_item->>'fulfillment_mode','stocked')='stocked'"
if reservation_sql.count(stock_restore_guard) < 2:
    fail("Order cancellation and expiry must restore inventory only for stocked order items.")

sw = (ROOT / "sw.js").read_text(encoding="utf-8")
match = re.search(r"const APP_SHELL = \[([\s\S]*?)\];", sw)
if not match:
    fail("Service worker APP_SHELL array not found")
else:
    for ref in re.findall(r"""["'](\./[^"']+)["']""", match.group(1)):
        target = ref.removeprefix("./")
        if not (ROOT / target).is_file():
            fail(f"Service worker precache asset missing: {target}")

manager_source = (ROOT / "manager/main.py").read_text(encoding="utf-8")
if not re.search(r'self\._permission_controls\[label\]\s*=\s*\(capability,\s*button\)', manager_source):
    fail("Manager member controls must retain their capability mapping.")
if 'widget.setVisible(capability in caps)' not in manager_source:
    fail("Manager member controls must be visibility-gated by capability.")
if 'APP_VERSION = "1.86.1"' not in manager_source:
    fail("Manager version marker is out of date.")
for required in ("def add_site_character(self):", "def site_character_animal_group(self,value):",
                 "동물 카테고리 선택", "전체 보기", "def remove_site_character(self,character_id):",
                 '"characters":characters', "len(characters)>300"):
    if required not in manager_source:
        fail(f"Manager dynamic character catalogue is missing: {required}")
if "settings.characters" not in app_js or "people.push(person)" not in app_js:
    fail("Storefront must load and display characters registered through the manager.")
admin_users_source = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if 'admin.rpc("sync_moamoa_character_catalog"' not in admin_users_source:
    fail("Saving homepage design must synchronize the active server-side gacha character catalogue.")
if "def edit_product_option_choices(self, group):" not in manager_source or "선택 항목 수정" not in manager_source or "선택 항목 삭제" not in manager_source:
    fail("Manager must provide guided editing and deletion of individual product option choices.")
if "def edit_product_gallery(self, existing=None):" not in manager_source or "선택 이미지 위로" not in manager_source or "선택 이미지 아래로" not in manager_source:
    fail("Manager must provide product gallery ordering and removal controls.")
if "def validate_campaign_schedule(self, starts, ends, label=" not in manager_source or "종료 일시는 시작 일시보다 뒤여야 합니다." not in manager_source or 'validate_campaign_schedule(starts,ends,"쿠폰")' not in manager_source or 'validate_campaign_schedule(starts,ends,"프로모션")' not in manager_source:
    fail("Coupon and promotion scheduling must validate ISO timestamps and chronological order.")
if "sales_monthly_table" not in manager_source or "monthly_rows=result.get(\"monthly\",[])" not in manager_source or "월별 정산" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Manager must show monthly settlement and export monthly expense details.")
if "sales_orders_table" not in manager_source or "edit_selected_order_expenses" not in manager_source or "save_order_expenses" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Manager must support per-order actual expense entry and reporting.")
if 'job.status==="issue"&&!!job.submitted_at' not in (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8") or 'job.get("status")=="issue" and job.get("submitted_at")' not in manager_source:
    fail("Submitted supplier jobs in issue status must remain visible for settlement.")
if "supplier_settlement_table" not in manager_source or "record_selected_supplier_payment" not in manager_source or "export_supplier_settlement_csv" not in manager_source or "settlement_terms_days" not in manager_source or "days_overdue" not in manager_source or "supplier_monthly_table" not in manager_source or "monthlyMap" not in (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8"):
    fail("Manager must provide supplier-level payable, paid and outstanding settlement management.")
if "get_supplier_settlement_summary" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8") or "build_supplier_settlement_export_rows" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Supplier settlement service and CSV export are required.")
if 'self.suppliers_table=QTableWidget(0,9)' not in manager_source or "integration_status" not in manager_source or 'integration_status: integrationStatus' not in (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8"):
    fail("Manager and API must persist and display supplier API onboarding status.")
if "moamoa_suppliers_integration_status_check" not in (ROOT / "supabase" / "migrations" / "20261201150000_supplier_integration_status.sql").read_text(encoding="utf-8"):
    fail("Supplier API onboarding status migration and constraint are required.")

if 'self.fulfillment_table=QTableWidget(0,10)' not in manager_source or '예상 제작 원가 합계' not in manager_source or '일정 지연 {late}건' not in manager_source:
    fail("Manager fulfillment dashboard must show estimated supplier costs and genuinely overdue jobs.")
if "self.sales_profit_label" not in manager_source or "잠정 매출총이익" not in manager_source or "orders_without_fulfillment" not in (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8"):
    fail("Manager must distinguish provisional margin from missing supplier-cost records.")
for marker in ("def load_suppliers(self):", "def load_fulfillment_jobs(self):",
               "def update_selected_fulfillment(self):", "def export_selected_fulfillment(self):", "def export_supplier_batch_orders(self):", "def show_fulfillment_history(self):",
               '"fulfillment_mode":fulfillment_mode', '"supplier_cost_krw":supplier_cost'):
    if marker not in manager_source:
        fail(f"Manager supplier-fulfillment feature missing: {marker}")
if "ensure_public_supabase_key(saved_key)" not in manager_source or 'self.store.save(self.cfg)' not in manager_source:
    fail("Manager must clear previously saved server-only Supabase keys at startup.")
if "safe_key=ensure_public_supabase_key(raw_key) if raw_key else" not in manager_source or "설정은 저장되지 않았습니다." not in manager_source:
    fail("Manager must reject Supabase server-only keys before saving settings.")
settings_service_source = (ROOT / "manager/services.py").read_text(encoding="utf-8")
if "ensure_public_supabase_key(stored_key)" not in settings_service_source:
    fail("SettingsStore must reject Supabase server-only keys before writing the settings file.")
if "table=QTableWidget(len(safe_rows),3)" not in manager_source or "def export_member_activity_csv(self):" not in manager_source:
    fail("Member activity history table and CSV export must be available.")
if "def sales_page(self):" not in manager_source or "def load_products(self):" not in manager_source or "def load_orders(self):" not in manager_source:
    fail("Manager product and order administration screens must be available.")
for marker in ("self.product_search_input", "self.product_status_filter", "def export_product_catalog_csv(self):",
               "build_product_catalog_export_rows", "def move_selected_promotion(self,direction):",
               "선택 배너 위로", "선택 배너 아래로"):
    if marker not in manager_source:
        fail(f"Manager product catalogue or promotion ordering feature missing: {marker}")
if '"is_active":bool(product.get("is_active",True))' not in manager_source:
    fail("Editing an archived product must preserve its inactive status.")
if "build_inventory_alerts" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8") or "inventory_alert_status" not in manager_source or "inventory_filter" not in manager_source or "def render_products(self):" not in manager_source:
    fail("Manager must display tested active-product inventory alerts.")
commerce_fn = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if "상품 이미지 미리보기" not in manager_source or "QPixmap(file_path)" not in manager_source:
    fail("Manager must preview local product images before uploading.")
if "def list_order_history(self,order_id):" not in settings_service_source:
    fail("Manager must expose order-specific audit history retrieval.")
if 'list_order_history: "orders_read"' not in commerce_fn or 'action === "list_order_history"' not in commerce_fn:
    fail("Admin API must restrict order history to the orders-read capability.")
if "def view_selected_order(self):" not in manager_source or "list_order_history(order[\"id\"])" not in manager_source:
    fail("Order details must provide order-specific status-change history.")
if "def export_orders_page_csv(self):" not in manager_source or "현재 페이지 CSV 내보내기" not in manager_source:
    fail("Manager must provide a permission-gated current-page order CSV export.")
if "build_order_export_rows" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Order CSV export must use the tested formula-safe row builder.")
if "def activate_product(self):" not in manager_source or "def next_order_page(self):" not in manager_source or "list_orders_page(" not in manager_source:
    fail("Manager must provide explicit product reactivation and paginated order browsing.")
if 'def load_sales_summary(self):' not in manager_source or 'def show_member_orders(self):' not in manager_source or 'def show_product_history(self):' not in manager_source:
    fail("Manager must provide sales summaries, member purchase history, and product change history.")
if "class MiniBarChart(QWidget):" not in manager_source or "def export_sales_summary(self):" not in manager_source or "def export_inventory_alerts(self):" not in manager_source:
    fail("Manager must provide sales charts and safe CSV exports for sales and inventory.")
if "build_sales_export_rows" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8") or "build_inventory_export_rows" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Sales and inventory CSV export builders are required.")
if "def track_selected_order(self):" not in manager_source or "선택 주문 배송 조회" not in manager_source:
    fail("Manager must provide one-click shipment tracking lookup for selected orders.")
if "build_member_order_export_rows" not in settings_service_source or "class MemberOrderExportTests" not in (ROOT / "manager" / "tests" / "test_data_safety.py").read_text(encoding="utf-8"):
    fail("Member order history must include tested purchase totals and formula-safe CSV export.")
if "주문 이력 CSV 저장" not in manager_source or "build_member_order_export_rows(rows)" not in manager_source:
    fail("Manager member purchase history must offer a CSV export with purchase summary.")
edge_audit_source = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if "unified_log_days_combo" not in manager_source or "set_unified_log_period" not in manager_source:
    fail("Unified operations timeline must offer selectable 7/30/90/365-day ranges.")
if "extended=True" not in manager_source or "list_admin_activity_logs(days=days)" not in manager_source:
    fail("Unified timeline must request expanded member and administrator audit history.")
if 'list_admin_activity_logs: "activity_logs_read"' not in edge_audit_source or 'if (action === "list_admin_activity_logs")' not in edge_audit_source or "offset < 5000" not in edge_audit_source:
    fail("Administrator audit history must be permission-gated and safely capped at 5,000 rows.")
if "body.extended === true" not in edge_audit_source or "extendedDays" not in edge_audit_source:
    fail("Extended member audit history must be date-limited and capped.")
if "def list_activity_logs(self, days=None, extended=False):" not in settings_service_source or "def list_admin_activity_logs(self, days=90):" not in settings_service_source:
    fail("Manager service must expose configurable audit history windows.")
if "UnifiedAuditTimelineTests" not in (ROOT / "manager" / "tests" / "test_data_safety.py").read_text(encoding="utf-8") or 'if key=="member" and details.get("actor")=="admin":' not in settings_service_source:
    fail("Unified audit timeline must avoid duplicate administrator events and test the merge behavior.")
if "def show_member_tier(self):" not in manager_source or "def calculate_member_tier(" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Manager must provide member purchase tier summaries.")
if 'action === "member_purchase_summary"' not in commerce_fn:
    fail("Admin API must provide member purchase tier summaries.")
if "target_tier" not in commerce_fn or "target_tier" not in manager_source or "moamoa_member_tier" not in (ROOT / "supabase" / "migrations" / "20261130090000_coupon_checkout.sql").read_text(encoding="utf-8"):
    fail("Tier-restricted coupon support is missing.")
if "getMyTierSummary" not in (ROOT / "cloud-sync.js").read_text(encoding="utf-8") or "tierSummary" not in (ROOT / "mypage.html").read_text(encoding="utf-8"):
    fail("Customer membership tier display is missing.")
if "def show_coupon_performance(self):" not in manager_source or "def show_repeat_purchase_summary(self):" not in manager_source:
    fail("Manager marketing and repeat purchase analytics are missing.")
if "def show_coupon_redemptions(self):" not in manager_source or "def list_coupon_redemptions(self,coupon_id):" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Manager must provide coupon redemption history.")
if "def marketing_page(self):" not in manager_source or "def coupon_form(self," not in manager_source or "def promotion_form(self," not in manager_source:
    fail("Manager must provide coupon and promotion administration.")
if "def site_design_page(self):" not in manager_source or "def save_site_design(self):" not in manager_source or "site_design_manage" not in manager_source:
    fail("Manager must provide capability-gated homepage design editing.")
if "def export_repeat_purchase_summary(self):" not in manager_source or "repeat_sales_share" not in manager_source or "one_time_customers" not in manager_source:
    fail("Manager must display expanded repeat-purchase KPIs and export a summary CSV.")
if "average_orders_per_customer" not in commerce_fn or "repeat_order_share" not in commerce_fn or "one_time_sales_krw" not in commerce_fn:
    fail("Admin API must return member-based repeat-purchase metrics.")
if "def show_site_design_history(self):" not in manager_source or "def restore_site_design_revision(self,table,dialog):" not in manager_source:
    fail("Manager must provide local homepage design revision browsing and restore.")
if "def save_site_design_revision(self,settings,label=" not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Local homepage design revision history storage is required.")
if "get_site_design" not in commerce_fn or "save_site_design" not in commerce_fn or "moamoa_site_settings" not in commerce_fn:
    fail("Admin API must provide protected homepage design settings.")
if not (ROOT / "site-design.js").is_file() or "moamoa:site-design-ready" not in (ROOT / "site-design.js").read_text(encoding="utf-8"):
    fail("Homepage design renderer is missing.")
for action in ("list_coupons","save_coupon","set_coupon_active","list_coupon_redemptions","coupon_performance_summary","list_promotions","save_promotion","set_promotion_active","repeat_purchase_summary"):
    if f'action === "{action}"' not in commerce_fn: fail(f"Marketing API action missing: {action}")
if 'const canManageOrdersAndRead = ["list_orders","list_order_history","list_fulfillment_jobs","list_fulfillment_events","sales_summary","supplier_settlement_summary"].includes(action)' not in commerce_fn:
    fail("Order managers must be able to read supplier settlement summaries.")
if 'supplier_settlement_summary: "orders_read"' not in commerce_fn or 'record_supplier_payment: "orders_manage"' not in commerce_fn or 'sales_summary: "orders_read"' not in commerce_fn or 'save_order_expenses: "orders_manage"' not in commerce_fn or 'list_member_orders: "orders_read"' not in commerce_fn or 'list_product_history: "products_manage"' not in commerce_fn:
    fail("Admin API must protect sales, member order, and product history actions with capabilities.")
if "self.order_search_input" not in manager_source or "clear_order_filters" not in manager_source:
    fail("Manager must provide order search and filter reset controls.")
if 'body.search' not in commerce_fn or 'body.from_date' not in commerce_fn or 'body.to_date' not in commerce_fn:
    fail("Admin API must validate and apply order search and date range filters.")
    fail("Manager must provide explicit product reactivation and paginated order browsing.")
commerce_sql_path = ROOT / "supabase-moamoa-commerce.sql"
commerce_fn = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if not commerce_sql_path.is_file():
    fail("Commerce schema migration is missing.")
else:
    commerce_sql = commerce_sql_path.read_text(encoding="utf-8")
    for required in ("moamoa_products", "moamoa_orders", "enable row level security", "revoke all on public.moamoa_orders from anon, authenticated"):
        if required not in commerce_sql.lower():
            fail(f"Commerce schema missing security/table definition: {required}")
for required in ('list_products: "products_manage"', 'save_product: "products_manage"', 'list_orders: "orders_read"', 'update_order: "orders_manage"', 'paid: ["preparing"]', 'nextStatus'):
    if required not in commerce_fn:
        fail(f"Commerce Edge Function missing server-side rule: {required}")

privacy_source = (ROOT / "privacy.html").read_text(encoding="utf-8")
terms_source = (ROOT / "terms.html").read_text(encoding="utf-8")
shop_html_source = (ROOT / "shop.html").read_text(encoding="utf-8")
if "실제 주소·전화번호 등 실 개인정보를 입력하지 말고 테스트용 정보를 사용" not in privacy_source:
    fail("Privacy policy must disclose test checkout personal-data handling and dummy-data guidance.")
if "실제 금액 청구나 상품 배송은 진행되지 않습니다" not in terms_source:
    fail("Terms must clearly state that checkout is test-only with no real charge or shipping.")
if "checkoutTestNotice" not in shop_html_source or "테스트용 정보를 입력해 주세요" not in shop_html_source:
    fail("Checkout must warn users not to enter real personal information in test mode.")

if "products_manage" not in manager_source or "orders_manage" not in manager_source:
    fail("Manager sales screens must be capability-gated.")
if 'upload_product_image' not in commerce_fn or 'moamoa-product-images' not in commerce_sql_path.read_text(encoding="utf-8"):
    fail("Product image upload must use the protected storage bucket and admin Edge Function.")
if 'def upload_product_image(self,file_path)' not in (ROOT / "manager" / "services.py").read_text(encoding="utf-8"):
    fail("Manager must provide validated product image upload.")

home_html = (ROOT / "index.html").read_text(encoding="utf-8")
if 'class="mini-avatar"' not in home_html or 'loading="eager" decoding="async" class="mini-avatar"' not in home_html:
    fail("The visible homepage account avatar must not be lazy-loaded.")
if 'fetchpriority="high"' not in home_html or "assets/moamoa-hero-scene.svg" not in home_html:
    fail("The fallback homepage hero artwork must load with high priority.")
if '"./assets/moamoa-hero-scene.svg"' not in (ROOT / "sw.js").read_text(encoding="utf-8"):
    fail("The fallback homepage hero artwork must be included in the offline app shell.")
home_css = (ROOT / "styles.css").read_text(encoding="utf-8")
home_css = (ROOT / "home.css").read_text(encoding="utf-8")
for required in ("height:14.55cqw", "top:50.72cqw", "height:15.75cqw", "flex:0 0 8cqw", "height:8cqw"):
    if required not in home_css:
        fail(f"Desktop homepage recommended-products layout regression: {required}")
for required in ("moa-hero-reference", "moa-main-cta", "showcase-tiles", "home-lower", "home-mypage-card", "무료 체험 뽑기"):
    if required not in home_html:
        fail(f"Homepage reference layout missing required element: {required}")
if "grid-template-columns:530fr 472fr 428fr" not in home_css or "grid-template-columns:61.9375cqw 31.125cqw" not in home_css:
    fail("Homepage desktop card rows must preserve the current approved reference proportions.")
if "width:100vw!important" not in home_css or "height:66.6875vw!important" not in home_css:
    fail("Homepage desktop hero background must remain full-bleed at the matching 3:2 canvas ratio.")
if "background-size:100% 100%!important" not in home_css or "background-image:var(--moa-hero-uploaded-bg)!important" not in home_css:
    fail("Homepage uploaded hero artwork must fill the matching-aspect-ratio banner background.")
if "app.js?v=20261229p" not in home_html:
    fail("Homepage must load the current shared application script version.")
if "refreshHomeTicketBalance();" not in app_js or "homeProfileLinks.hidden=!user;" not in app_js or "const productList=$('productList');" not in app_js or "if(!productList)return;" not in app_js or "MOAMOA WELCOME" not in app_js or "로그인하고" not in app_js or "나만의 친구를 모아보세요." not in app_js or '<nav class="profile-links" aria-label="마이페이지 메뉴">' not in home_html or 'id="homeGachaTicketBalance"' not in home_html:
    fail("Homepage account navigation and collection details must be reserved for signed-in members.")
if "body.home-page .home-mypage-card [hidden]{display:none!important}" not in home_css:
    fail("Homepage account card must respect hidden attributes despite component display styles.")
if home_html.count('class="home-product-item" hidden') != 4 or "body.home-page .home-product-item[hidden]{display:none!important}" not in home_css:
    fail("Homepage demo recommendation cards must remain hidden until live products resolve.")
if "home-auth-pending" not in home_html or "home-auth-pending" not in home_css or "home-auth-pending" not in home_html[home_html.find("const body=document.body"):]:
    fail("Homepage must prevent guest/member action flicker until the saved auth session resolves.")
if "let sessionResolved=false" not in home_html or "if(!sessionResolved)resolveSession(null)" not in home_html:
    fail("Homepage auth timeout must not overwrite a session already resolved as signed in.")
home_ranking_source = (ROOT / "home-ranking.js").read_text(encoding="utf-8")
if "moamoa:character-catalog-ready" not in home_ranking_source or "configuredRanking" not in home_ranking_source:
    fail("Homepage manual ranking must refresh when the character catalogue changes.")
if '["tori","mongi","paenggu"]' not in home_ranking_source:
    fail("Homepage TOP 3 must use safe default recommendations until manager selections are saved.")
if "body.home-page .moa-home-v2,\n  body.home-page .moa-hero-reference" not in home_css or "box-sizing:border-box!important" not in home_css:
    fail("Mobile homepage main and hero must use border-box sizing to prevent horizontal overflow.")
home_css_link = re.search(r'<link[^>]+href=["\']home\.css\?v=([^"\']+)["\']', home_html)
if not home_css_link or not home_css_link.group(1).strip():
    fail("Homepage must load a versioned home stylesheet.")
if 'body.home-page .product-art-slot:not([style*="background-image"])' not in home_css:
    fail("Homepage must prevent empty product artwork placeholders from flashing before artwork loads.")
if 'id="homeProfileAvatarButton"' not in home_html or 'id="homeProfileAvatarImage"' not in home_html:
    fail("Homepage must expose the collectible profile avatar picker.")
if "moamoa_avatar_character_id" not in app_js or "loadLocalData().owned" not in app_js or "MOAMOA_CHARACTER_ART" not in app_js or "MOAMOA_PROFILE_DEFAULT_AVATAR" not in app_js or "profile_default_avatar_url" not in app_js:
    fail("Profile avatars must use manager-uploaded animal artwork and the separately managed default profile image.")
if "self.design_profile_default_avatar" not in manager_source or "upload_site_profile_default_avatar" not in manager_source or "profile_default_avatar_url" not in manager_source:
    fail("Manager must support a separately uploaded default profile image.")
if "def add_site_icon(self):" not in manager_source or "def render_site_icons(self):" not in manager_source or '"icons":icons' not in manager_source or '"home_icon_map":home_icon_map' not in manager_source:
    fail("Manager must provide a reusable icon library and menu/category assignments.")
if "MOAMOA_ICONS" not in site_design_js or "menu_icon_keys" not in site_design_js or "home_icon_map" not in site_design_js:
    fail("Homepage must apply managed icons to shared navigation and category tiles.")
if "profile_character_art" not in manager_source or "upload_site_character_profile_art" not in manager_source or "update_site_character_profile_image_value" not in manager_source:
    fail("Manager must maintain separate per-character profile artwork without replacing catalogue artwork.")
if "MOAMOA_PROFILE_CHARACTER_ART" not in app_js or "settings.profile_character_art" not in app_js or "window.MOAMOA_PROFILE_CHARACTER_ART&&window.MOAMOA_PROFILE_CHARACTER_ART[id]" not in app_js:
    fail("Profile picker must use its dedicated artwork map, separate from catalogue artwork.")
site_design_source = (ROOT / "site-design.js").read_text(encoding="utf-8")
if "Homepage category tiles are navigation only" not in site_design_source or "dataset.categoryCount" not in site_design_source or "전체 카테고리" not in site_design_source or "activeSiteSettings?.home_art?.[artKeys[index]]" not in site_design_source:
    fail("Homepage must keep configured category navigation visible and use manager-uploaded artwork only.")
if "requestedShopCategory" not in app_js or "cats.includes(requestedShopCategory)" not in app_js:
    fail("Shop must apply a homepage category link as its initial category filter.")
if "굿즈 카테고리" not in home_html:
    fail("Homepage must label the product panel as product categories.")

if "Compact desktop header" not in home_css or "font-size:clamp(13px,.92cqw,16px)" not in home_css or "width:9.8cqw!important" not in home_css:
    fail("Homepage desktop header must keep navigation and account controls compact at wide viewport sizes.")
if "TOP 3 portraits: enlarge the circular artwork while preserving the existing gold/silver/bronze podium and badges" not in home_css or "border-radius:50%!important" not in home_css or "background:radial-gradient(circle at 32% 25%,#fff8c9" not in home_css:
    fail("Homepage TOP 3 portraits must be circular while preserving the gold/silver/bronze podium styling.")
if "Remove medal ribbon tails" not in home_css or "content:none!important" not in home_css[home_css.find("Remove medal ribbon tails"):]:
    fail("Homepage TOP 3 medal ribbon tails must stay removed.")
if "@media (min-width:901px) and (max-width:1200px)" not in home_css or "aspect-ratio:1600/1120" not in home_css or "font-size:clamp(16px,1.5cqw,19px)" not in home_css:
    fail("Homepage compact desktop layout must preserve readable typography and sufficient vertical space.")
if "inset:0!important" not in home_css[home_css.find("Full-card artwork treatment"): ] or "object-fit:cover!important" not in home_css[home_css.find("Full-card artwork treatment"): ] or "background-size:cover!important" not in home_css[home_css.find("Full-card artwork treatment"): ]:
    fail("Homepage new-character, gacha and seasonal artwork must cover their full feature cards.")
if "Final artwork geometry guard: seasonal imagery must cover the entire card" not in home_css or "body.home-page .home-card-season>.spring-art-slot" not in home_css[home_css.find("Final artwork geometry guard: seasonal imagery must cover the entire card"):] or "width:100%!important" not in home_css[home_css.find("Final artwork geometry guard: seasonal imagery must cover the entire card"):]:
    fail("Homepage seasonal artwork must remain full-card width after all desktop overrides.")
if "Recommended-products empty and error state visibility" not in home_css or "body.home-page .home-card-products .notice:not([hidden])" not in home_css or "display:flex!important" not in home_css[home_css.find("Recommended-products empty and error state visibility"):]:
    fail("Homepage recommendation empty and error notices must remain visible when live products are unavailable.")
site_design_source = (ROOT / "site-design.js").read_text(encoding="utf-8")
if 'products:".home-products .section-title-row h2"' not in site_design_source:
    fail("Homepage editor must update the visible recommended-products heading.")
if 'products:".home-products h3"' in site_design_source:
    fail("Homepage editor must not target a missing products heading element.")

# Keep every application page on the same catalogue-aware script revision.
for page_name in ("auth.html", "character.html", "collection.html", "event.html", "gacha.html", "mypage.html", "orders.html", "privacy.html", "shop.html", "terms.html"):
    page_source = (ROOT / page_name).read_text(encoding="utf-8")
    if "app.js?v=20261229p" not in page_source:
        fail(f"{page_name}: application script cache version is out of sync.")

app_source = (ROOT / "app.js").read_text(encoding="utf-8")
if "people[index].custom===true&&!catalogueIds.has(people[index].id)" not in app_source:
    fail("Removed custom characters must be reconciled from the live site catalogue.")

shop_source = (ROOT / "app.js").read_text(encoding="utf-8")
shop_page = (ROOT / "shop.html").read_text(encoding="utf-8")
if "options:Object.fromEntries" not in shop_source or "/^[\\w가-힣 -]{1,60}$/" not in shop_source:
    fail("Cart persistence must retain validated product option selections.")
for required in ("visibleShopProducts", "shopSearch", "shopSort", "shopStock", "goods-stock", "재고 부족"):
    if required not in shop_source and required not in shop_page:
        fail(f"Shop catalogue missing search/sort/stock feature: {required}")
import re
cache_match = re.search(r'moamoa-shell-v(\d+)', (ROOT / "sw.js").read_text(encoding="utf-8"))
if not cache_match or int(cache_match.group(1)) < 48:
    fail("Service worker cache must be bumped for the latest shared asset versions.")
order_sql = (ROOT / "supabase-moamoa-order-reservations.sql").read_text(encoding="utf-8")
storefront_fn = (ROOT / "supabase" / "functions" / "storefront-orders" / "index.ts").read_text(encoding="utf-8")
for required in ("pg_advisory_xact_lock", "for update", "stock_quantity = stock_quantity - v_qty", "idempotency_key", "interval '15 minutes'", "expire_moamoa_order_reservations", "cancel_moamoa_order", "moamoa-user:", "v_existing.user_id is distinct from p_user_id"):
    if required not in order_sql.lower():
        fail(f"Order SQL missing atomic reservation safeguard: {required}")
for required in ("payment_status in ('unverified','pending')", "결제 승인 확인 중인 주문은 지금 취소할 수 없습니다"):
    if required not in order_sql:
        fail(f"Order SQL missing payment/expiry race safeguard: {required}")
for required in ('payment_status: "processing"', '.eq("payment_status", "processing")', 'api.tosspayments.com/v1/payments/', 'AbortSignal.timeout'):
    if required not in storefront_fn:
        fail(f"Storefront payment handler missing concurrency/reconciliation safeguard: {required}")
for required in ('create_moamoa_order', 'list_my_orders', 'cancel_my_order', 'get_payment_config', 'confirm_payment', 'TOSS_SECRET_KEY', 'test_', 'auth.getUser', 'user.id'):
    if required not in storefront_fn:
        fail(f"Storefront order API missing authentication/ownership safeguard: {required}")

admin_fn = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
admin_order_block = admin_fn.split('if (action === "update_order") {', 1)[-1].split('if (action === "set_admin_capabilities") {', 1)[0]
for required in ('pending_payment: ["cancelled"]', 'payment_status', 'cancel_moamoa_order', 'from: current.status', 'to: nextStatus'):
    if required not in admin_order_block:
        fail(f"Admin order API missing safe state transition/cancellation handling: {required}")
if '.eq("status", current.status)' not in admin_order_block:
    fail("Admin order API must use compare-and-set status updates to prevent stale concurrent changes.")
if 'v_order.payment_status not in (\'unverified\',\'pending\')' not in order_sql:
    fail("Order cancellation RPC must reject payment processing and already-paid orders.")
for required in ('createStoreOrder', 'listMyOrders', 'getTossPaymentConfig', 'confirmTossPayment'):
    if required not in (ROOT / "cloud-sync.js").read_text(encoding="utf-8"):
        fail(f"Cloud client missing storefront order helper: {required}")
for required in ('checkoutDialog', 'productDetailDialog', 'orderSuccess', 'startTossPayment', 'requestTossPayment'):
    if required not in (ROOT / "shop.html").read_text(encoding="utf-8"):
        fail(f"Shop page missing order/detail UI: {required}")

if not (ROOT / "orders.html").exists() or not (ROOT / "orders.js").exists():
    fail("Customer order history page and script must be present.")

manager_source = (ROOT / "manager" / "main.py").read_text(encoding="utf-8")
if 'def view_selected_order(self):' not in manager_source or 'dialog.setTextFormat(Qt.PlainText)' not in manager_source:
    fail("Manager order detail view must render customer data as plain text.")
orders_ui = (ROOT / "orders.js").read_text(encoding="utf-8")
if "order-progress" not in orders_ui or "order-tracking" not in orders_ui or "search.naver.com/search.naver?query=" not in orders_ui:
    fail("Customer order history must show a progress timeline and parcel tracking lookup.")
if ".order-progress" not in (ROOT / "styles.css").read_text(encoding="utf-8") or ".order-tracking" not in (ROOT / "styles.css").read_text(encoding="utf-8"):
    fail("Customer order timeline and tracking panel styles must be present.")
if 'processing:"결제 승인 확인 중"' not in orders_ui or 'order.payment_status!=="processing"' not in orders_ui:
    fail("Customer order history must show and protect payment processing state.")
if 'order.get("payment_status")=="processing"' not in manager_source or "결제 승인 확인 중" not in manager_source:
    fail("Manager must show and protect payment processing orders.")

# Successful payment return must restore the signed-in session and confirm the
# PG result through the authenticated server function; browser state is not proof.
payment_result = (ROOT / "payment-result.js").read_text(encoding="utf-8")
payment_success = (ROOT / "payment-success.html").read_text(encoding="utf-8")
for required in ("authReady", "confirmTossPayment", "paymentKey", "orderId", "amount"):
    if required not in payment_result:
        fail(f"Payment result handler missing server confirmation flow: {required}")
for required in ("cloud-sync.js", "payment-result.js", "supabase-config.js"):
    if required not in payment_success:
        fail(f"Payment success page missing required session/confirmation script: {required}")

catalogue_source = (ROOT / "cloud-sync.js").read_text(encoding="utf-8")
if 'if(Array.isArray(data))' not in catalogue_source or 'products-ready' not in catalogue_source:
    fail("Cloud catalogue must dispatch successful empty product lists as well as non-empty lists.")
if 'shopHasLiveCatalogue=true;' not in shop_source or 'if(!rows.length)return;' in shop_source:
    fail("Shop must treat an empty live catalogue as authoritative instead of showing demo goods.")
if '현재 판매 중인 상품이 없습니다.' not in shop_source:
    fail("Shop must show a clear empty-state message when no live products are active.")

for required in ('category','gallery_urls','option_groups'):
    if required not in admin_fn or required not in catalogue_source:
        fail(f"Product catalogue API is missing {required} metadata.")
shop_html = (ROOT / "shop.html").read_text(encoding="utf-8")
if 'detailGallery' not in shop_html or 'detailOptions' not in shop_html:
    fail("Shop product details must include image gallery and option information.")
if 'shopCategory' not in shop_source or 'shopCategoryFilter' not in shop_source:
    fail("Shop must support filtering the live product catalogue by category.")
if 'gallery_urls' not in manager_source or 'option_groups' not in manager_source:
    fail("Manager must support editing product image galleries and option groups.")

option_order_sql = (ROOT / "supabase-moamoa-product-options-orders.sql").read_text(encoding="utf-8")
for required in ("v_option_snapshot", "price_delta_krw", "필수 옵션을 선택해 주세요", "'options',v_option_snapshot"):
    if required not in option_order_sql:
        fail(f"Order option validation is missing: {required}")
for required in ("options: Array.isArray(item?.options)", "p_items: items.map"):
    if required not in (ROOT / "supabase" / "functions" / "storefront-orders" / "index.ts").read_text(encoding="utf-8"):
        fail(f"Storefront order API missing option support: {required}")
for required in ("addProductToCart", "selectedOptionPrice", "cartLinePrice", "data-option-group"):
    if required not in shop_source:
        fail(f"Shop cart is missing product option selection: {required}")

if 'draw_free_character_for_animal' not in (ROOT / "cloud-sync.js").read_text(encoding="utf-8"):
    fail("Animal-specific gacha must call the server RPC.")
cloud_sync_js = (ROOT / "cloud-sync.js").read_text(encoding="utf-8")
if 'const validCharacterId=x=>typeof x==="string"&&/^[a-zA-Z0-9_-]{1,60}$/.test(x);' not in cloud_sync_js or "filter(validCharacterId)" not in cloud_sync_js or "validIds" in cloud_sync_js:
    fail("Cloud collection must validate safe character ID formats without a fixed allowlist.")
if "renderGachaRoster" not in app_js or "gachaAnimalSelect" not in (ROOT / "gacha.html").read_text(encoding="utf-8"):
    fail("Gacha page must provide dynamic animal groups and selection controls.")
if "moamoa_draw_free_character_for_animal" not in (ROOT / "supabase-moamoa-gacha-modes.sql").read_text(encoding="utf-8"):
    fail("Animal-specific gacha SQL migration is missing.")

# Character bible must contain 13 preserved IDs and 37 fully described new concepts.
character_bible_path = ROOT / "data" / "character-bible.json"
if not character_bible_path.is_file():
    fail("MOAMOA character bible is missing.")
else:
    character_bible = json.loads(character_bible_path.read_text(encoding="utf-8"))
    existing_characters = character_bible.get("existing_characters", [])
    new_characters = character_bible.get("new_characters", [])
    expected_existing = {"tori","mongi","paenggu","nabi","ppiyak","mochi","dori","coco","mongsil","rangi","hamji","kkurung","kkungdi"}
    if {item.get("id") for item in existing_characters} != expected_existing:
        fail("Character bible must preserve all 13 existing character IDs.")
    if len(new_characters) != 37 or len(existing_characters) + len(new_characters) != 50:
        fail("Character bible must define 37 new concepts and 50 total characters.")
    all_ids = [item.get("id") for item in existing_characters + new_characters]
    if len(all_ids) != len(set(all_ids)):
        fail("Character bible contains duplicate character IDs.")
    for item in new_characters:
        for field in ("id","name","animal","variety","rarity","appearance","personality","accessory","favorite","tagline","art_direction","art_prompt","asset_path","description","story"):
            if not item.get(field):
                fail(f"New character {item.get('id','?')} is missing {field}.")
        if item.get("gacha_status") != "inactive_until_art_and_review":
            fail(f"New character {item.get('id','?')} must remain inactive until artwork review.")
        if item.get("asset_status") != "concept_only":
            fail(f"New character {item.get('id','?')} must remain concept-only until final art is approved.")
        if "transparent capsule window embedded in the center of the belly" not in item.get("art_direction", ""):
            fail(f"New character {item.get('id','?')} is missing the signature belly capsule art direction.")
        if "MANDATORY BRAND FEATURE" not in item.get("art_prompt", "") or "unobstructed" not in item.get("art_prompt", ""):
            fail(f"New character {item.get('id','?')} art prompt must enforce the unobstructed belly capsule window.")
        if item.get("asset_path") != f"assets/characters/{item.get('id')}.webp":
            fail(f"New character {item.get('id','?')} has an invalid future asset path.")
        if "을(를)" in item.get("story", ""):
            fail(f"New character {item.get('id','?')} story contains an unpolished Korean particle placeholder.")

# Gacha draws and animal-specific draws must share a private, server-authoritative catalog.
catalog_sql = (ROOT / "supabase-moamoa-server-validation.sql").read_text(encoding="utf-8")
animal_gacha_sql = (ROOT / "supabase-moamoa-gacha-modes.sql").read_text(encoding="utf-8")
for required in ("private.moamoa_character_catalog", "foreign key (character_id)", "where is_active", "array_agg(character_id"):
    if required not in catalog_sql.lower():
        fail(f"Server gacha catalog migration is missing: {required}")
if "where is_active and animal_group=p_animal" not in animal_gacha_sql:
    fail("Animal-specific draw must select from the active private character catalog.")
roadmap_path = ROOT / "data" / "character-expansion-roadmap.json"
if not roadmap_path.is_file():
    fail("Character expansion roadmap is missing.")
else:
    roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
    groups = roadmap.get("groups", [])
    if sum(int(group.get("target_count", 0)) for group in groups) != 50 or len(groups) != 11:
        fail("Character roadmap must define 11 animal groups and 50 target characters.")
    if len(roadmap.get("current_active_character_ids", [])) != 13:
        fail("Character roadmap must preserve the 13 existing character IDs.")
    if not any("transparent gacha capsule window" in rule for rule in roadmap.get("design_rules", [])):
        fail("Character roadmap must preserve the signature belly capsule-window design.")


manager_ui_source = (ROOT / "manager" / "main.py").read_text(encoding="utf-8")
if 'APP_VERSION = "1.86.1"' not in manager_ui_source:
    fail("Manager application version must be 1.86.0.")
for required in ("self.sidebar=side", "self.compact_nav=QComboBox()", "def resizeEvent(self, event):", "self.width() < 900"):
    if required not in manager_ui_source:
        fail(f"Manager compact navigation is missing: {required}")

manager_services_source = (ROOT / "manager" / "services.py").read_text(encoding="utf-8")
manager_tests_source = (ROOT / "manager" / "tests" / "test_data_safety.py").read_text(encoding="utf-8")
if "def import_product_catalog_csv(self):" not in manager_source or "상품 CSV 가져오기" not in manager_source or "parse_product_catalog_import_rows" not in manager_source:
    fail("Manager must provide validated bulk product CSV import.")
if "def export_product_import_template(self):" not in manager_source or "상품 CSV 양식 저장" not in manager_source:
    fail("Manager must provide a downloadable product CSV import template.")
if "def export_product_profitability_csv(self):" not in manager_source or "상품 수익성 보고서 CSV" not in manager_source or "build_product_profitability_rows" not in manager_services_source:
    fail("Manager must provide a formula-safe product profitability report.")
if "def build_order_attention_alerts(" not in manager_services_source or "build_order_attention_alerts(self._orders)" not in manager_source or "order_attention_status" not in manager_source:
    fail("Manager must provide order aging and fulfilment attention alerts.")
if "class OrderAttentionAlertTests" not in manager_tests_source:
    fail("Order attention alert regression tests are required.")
if "class ProductProfitabilityReportTests" not in manager_tests_source:
    fail("Product profitability report regression tests are required.")
if "def parse_product_catalog_import_rows(" not in manager_services_source or "class ProductCatalogImportTests" not in manager_tests_source:
    fail("Bulk product import parser and regression tests are required.")

manager_ui_source = (ROOT / "manager" / "main.py").read_text(encoding="utf-8")
edge_source = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if "ten_plus_order_customers" not in manager_ui_source or "five_to_nine_order_customers" not in manager_ui_source:
    fail("VIP and loyal customer purchase frequency segments are required.")
if "two_order_customers" not in manager_ui_source or "five_plus_order_customers" not in manager_ui_source:
    fail("Repeat-purchase analysis must display customer frequency segments.")
if "ten_plus_order_customers:tenPlusOrder.length" not in edge_source:
    fail("Admin API must return VIP customer frequency segments.")
if "item.orders>=5&&item.orders<=9" not in edge_source or "item.orders>=10" not in edge_source:
    fail("VIP and loyal customer segment boundaries must be explicit.")
if "five_to_nine_order_sales_krw" not in manager_ui_source or "ten_plus_order_sales_krw" not in manager_ui_source:
    fail("VIP and loyal customer sales totals must be included in the manager export.")
if "two_order_customers:twoOrder.length" not in edge_source:
    fail("Admin API must return repeat-purchase frequency segments.")


purchase_segment_migration = ROOT / "supabase" / "migrations" / "20261226034218_moamoa_coupon_purchase_segments.sql"
if not purchase_segment_migration.is_file():
    fail("Coupon purchase-frequency migration is missing.")
else:
    purchase_segment_sql = purchase_segment_migration.read_text(encoding="utf-8")
    for required in ("target_purchase_segment", "moamoa_coupon_purchase_segment_allowed", "guard_moamoa_coupon_purchase_segment", "preview_moamoa_coupon"):
        if required not in purchase_segment_sql:
            fail(f"Coupon purchase-frequency migration is missing: {required}")

if "target_purchase_segment" not in manager_ui_source or "show_purchase_segment_summary" not in manager_ui_source:
    fail("Coupon management must support purchase-frequency targeting and audience-size reporting.")
if "target_purchase_segment" not in edge_source or "purchase_segment_summary" not in edge_source:
    fail("Admin API must validate and report coupon purchase-frequency segments.")


webhook_source_path = ROOT / "supabase" / "functions" / "toss-payment-webhook" / "index.ts"
if not webhook_source_path.is_file():
    fail("Toss payment webhook source is missing.")
else:
    webhook_source = webhook_source_path.read_text(encoding="utf-8")
    for required in ("tosspayments-webhook-signature", "tosspayments-webhook-transmission-time", "crypto.subtle.verify", "TOSS_WEBHOOK_SECURITY_KEY", "PAYMENT_STATUS_CHANGED", "totalAmount", "payment_transaction_id"):
        if required not in webhook_source:
            fail(f"Toss payment webhook is missing required verification: {required}")

# All pages must use the same current shared design script cache key.
site_design_versions = {}
for page in pages:
    html = page.read_text(encoding="utf-8")
    found = re.findall(r"site-design[.]js[?]v=([A-Za-z0-9._-]+)", html)
    if found:
        site_design_versions[page.name] = found
if any(versions != ["20261229n"] for versions in site_design_versions.values()):
    fail(f"Pages must use the current shared site-design.js version: {site_design_versions}")

# Keep the offline fallback on the same shared stylesheet revision as application pages.
shared_style_versions = {}
for page in pages:
    html = page.read_text(encoding="utf-8")
    found = re.findall(r"styles[.]css[?]v=([A-Za-z0-9._-]+)", html)
    if found:
        shared_style_versions[page.name] = found
if any(versions != ["20261229b"] for versions in shared_style_versions.values()):
    fail(f"Pages must use the current shared styles.css version: {shared_style_versions}")

# PWA install behavior and the shared accessibility layer must not be served from stale URLs.
pwa_versions = {}
for page in pages:
    html = page.read_text(encoding="utf-8")
    found = re.findall(r"pwa[.]js[?]v=([A-Za-z0-9._-]+)", html)
    if found:
        pwa_versions[page.name] = found
if any(versions != ["20261229a"] for versions in pwa_versions.values()):
    fail(f"Pages must use the current PWA install script version: {pwa_versions}")
shared_css = (ROOT / "styles.css").read_text(encoding="utf-8")
for required in (":focus-visible", "prefers-reduced-motion: reduce", "touch-action:manipulation"):
    if required not in shared_css:
        fail(f"styles.css: shared accessibility rule is missing: {required}")
if "min-width:44px!important" not in shared_css or "min-height:44px!important" not in shared_css:
    fail("styles.css: shared mobile header controls must meet 44px touch target dimensions.")

# The homepage must respect operating-system reduced-motion preferences.
home_css = (ROOT / "home.css").read_text(encoding="utf-8")
index_html = (ROOT / "index.html").read_text(encoding="utf-8")
if "prefers-reduced-motion: reduce" not in home_css:
    fail("home.css: reduced-motion accessibility support is required.")
if "body.home-page .moamoa-top::before" in home_css and "background:#ffffffdf" in home_css:
    fail("home.css: desktop header must not add the non-reference translucent white band.")
if not re.search(r'href="home[.]css[?]v=[^"]+"', index_html):
    fail("index.html: homepage stylesheet must use a cache-busted version.")

# Homepage featured characters are selected manually in the manager, never by member ownership counts.
if "window.MOAMOA_CHARACTER_CATALOG" not in app_js:
    fail("app.js must expose the current in-memory character catalogue for homepage ranking labels and artwork.")
if "모든 동물 도감 ('+getAvailablePeople().length+'종)" not in app_js:
    fail("Collection filter counts must include only characters whose release is currently available.")
ranking_script = ROOT / "home-ranking.js"
if not ranking_script.is_file():
    fail("Homepage manual recommendation ranking script is missing.")
else:
    ranking_source = ranking_script.read_text(encoding="utf-8")
    for required in ("home_ranking", "moamoa:site-design-applied"):
        if required not in ranking_source:
            fail(f"Homepage manual ranking is missing: {required}")
    if 'rpc("get_character_popularity")' in ranking_source or "owner_count" in ranking_source:
        fail("Homepage ranking must not use member ownership counts.")
if 'home-ranking.js?v=20261229j' not in index_html or '"./home-ranking.js"' not in sw:
    fail("Homepage manual ranking script must be loaded and included in the offline app shell.")
if '.home-card-rank:not(.rank-ready) .rank-art img[src^="assets/"]' not in home_css:
    fail("Homepage must hide starter SVG ranking artwork before live ranking resolves.")
for artwork_class in ("new-character-slot","gift-art-slot"):
    artwork_match = re.search(r'<img[^>]*class="[^"]*' + re.escape(artwork_class) + r'[^"]*"[^>]*>', index_html)
    if not artwork_match or 'loading="eager"' not in artwork_match.group(0):
        fail(f"index.html: above-the-fold {artwork_class} artwork must load eagerly.")
rank_matches = re.findall(r'<div class="home-art-slot rank-art"><img[^>]*>', index_html)
if len(rank_matches) != 3 or any('loading="eager"' not in item for item in rank_matches):
    fail("index.html: all TOP 3 artwork must load eagerly.")
if "window.matchMedia('(min-width: 901px)').matches" not in app_js or app_js.count("toggle.addEventListener('click'") != 1:
    fail("app.js: mobile navigation must have one controller and match the 900px responsive breakpoint.")
if "const hamburger=$('hamb'),mobileNav=$('nav')" in app_js:
    fail("app.js: legacy duplicate mobile navigation controller must be removed.")
if 'loading="lazy" decoding="async"' not in app_js or 'loading="eager" decoding="async"' not in app_js:
    fail("app.js: catalogue images must lazy-load and the gacha result must decode promptly.")
if 'min-width:44px!important' not in home_css or 'min-height:44px!important' not in home_css:
    fail("home.css: mobile header controls must meet 44px touch target dimensions.")

announcement_source = (ROOT / "announcements.js").read_text(encoding="utf-8")
for required in ("character_news", "home-card-new", "image_url", "announcement_type", "publish_at", "show_teaser", "new_until", "출시 예정"):
    if required not in announcement_source: fail(f"Character launch news rendering is missing: {required}")
manager_source = (ROOT / "manager" / "main.py").read_text(encoding="utf-8")
if 'self.announcement_type=QComboBox()' not in manager_source or 'self.announcement_character=QComboBox()' not in manager_source or 'def upload_announcement_art(self):' not in manager_source or 'self.announcement_schedule_enabled=QCheckBox' not in manager_source or 'self.announcement_teaser=QCheckBox' not in manager_source:
    fail("Manager must provide announcement type and linked character controls.")
schedule_migration = ROOT / "supabase" / "migrations" / "20261228210000_announcement_scheduling_and_teasers.sql"
if not schedule_migration.exists():
    fail("Announcement scheduling migration is missing.")
else:
    migration_source = schedule_migration.read_text(encoding="utf-8")
    for required in ("publish_at", "show_teaser", "new_until", "enable row level security"):
        if required not in migration_source.lower(): fail(f"Announcement schedule migration is missing: {required}")
admin_api = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
if 'announcement_type: announcementType' not in admin_api or 'character_id: characterId || null' not in admin_api or 'publish_at: publishAt ? publishAt.toISOString() : null' not in admin_api:
    fail("Admin API must persist typed character launch news metadata.")

# Scheduled character releases must gate both the authoritative gacha pool and public catalogue.
release_migration = ROOT / "supabase" / "migrations" / "20261228212000_character_release_gacha_gating.sql"
if not release_migration.is_file():
    fail("Scheduled character release gating migration is missing.")
else:
    release_sql = release_migration.read_text(encoding="utf-8").lower()
    for required in ("get_available_character_catalog", "moamoa_get_available_character_catalog", "security invoker", "announcement_type = 'character_news'", "a.publish_at > now()", "private.moamoa_draw_free_character", "private.moamoa_draw_free_character_for_animal"):
        if required not in release_sql:
            fail(f"Scheduled character release gating migration is missing: {required}")
if 'rpc("get_available_character_catalog")' not in (ROOT / "cloud-sync.js").read_text(encoding="utf-8"):
    fail("Client must load the server-filtered character release catalogue.")
if "moamoa:character-catalog-ready" not in app_js or "getAvailablePeople()" not in app_js or "MOAMOA_IS_CHARACTER_AVAILABLE" not in app_js or "availablePeople.length>0&&n>=availablePeople.length" not in app_js:
    fail("Character collection and gacha UI must respect scheduled release availability.")


# Public home ranking and character profile must not expose scheduled unreleased characters.
release_popularity_migration = ROOT / "supabase" / "migrations" / "20261228213000_exclude_unreleased_characters_from_home_ranking.sql"
if not release_popularity_migration.is_file():
    fail("Scheduled release filtering for homepage popularity is missing.")
else:
    popularity_sql = release_popularity_migration.read_text(encoding="utf-8").lower()
    if "announcement_type = 'character_news'" not in popularity_sql or "announcement.publish_at > now()" not in popularity_sql:
        fail("Homepage popularity must exclude scheduled unreleased characters.")
character_page = (ROOT / "character.html").read_text(encoding="utf-8")
for required in ("MOAMOA_AVAILABLE_CHARACTER_IDS", "아직 공개 전인 친구예요.", "moamoa:character-catalog-ready"):
    if required not in character_page:
        fail(f"Character profile release gate is missing: {required}")

# Homepage title artwork must be editable from the manager and rendered as accessible responsive image text.
if "title_image_url" not in manager_source or "def upload_site_hero_title_image(self):" not in manager_source:
    fail("Manager must upload and persist the homepage hero typography artwork.")
site_design_source = (ROOT / "site-design.js").read_text(encoding="utf-8")
if "hero.title_image_url" not in site_design_source or "moa-hero-title-art" not in site_design_source:
    fail("Homepage must render the manager-uploaded hero typography artwork with accessible alt text.")
# Uploaded image replacements must be race-safe and avoid showing stale artwork while loading.
for required in ('node.dataset.moaImageRequest=requestKey', 'node.style.visibility="hidden"', 'node.dataset.moaImageRequest===requestKey', 'logo.dataset.moaLogoRequest===logoUrl', 'heroSection.classList.remove("has-uploaded-hero-background")', 'img.dataset.moaPageImageUrl!==pageImageUrl', 'pageImageProbe.onerror'):
    if required not in site_design_source:
        fail(f"Site design image loading must reject stale artwork: {required}")

# Mobile navigation must be operable by touch, keyboard and assistive technology.
if app_js.count("toggle.addEventListener('click'") != 1 or "closeNav({restoreFocus:true})" not in app_js:
    fail("app.js: mobile navigation must have exactly one working toggle and keyboard dismissal.")
if "const hamburger=$('hamb'),mobileNav=$('nav')" in app_js:
    fail("app.js: legacy duplicate mobile navigation controller must be removed.")
if "window.matchMedia('(min-width: 901px)').matches" not in app_js:
    fail("app.js: mobile navigation breakpoint must match the 900px responsive layout.")
for page in pages:
    html = page.read_text(encoding="utf-8")
    hamburger = re.search(r"""<button\b(?=[^>]*\bid=["']hamb["'])[^>]*>""", html)
    if hamburger:
        tag = hamburger.group(0)
        if not re.search(r"""\btype=["']button["']""", tag):
            fail(f"{page.name}: mobile navigation toggle must use type=button.")
        if not re.search(r"""\baria-controls=["']nav["']""", tag) or not re.search(r"""\baria-expanded=["']false["']""", tag):
            fail(f"{page.name}: mobile navigation toggle must expose its controlled menu state.")
        if not re.search(r"""<nav\b(?=[^>]*\bid=["']nav["'])""", html):
            fail(f"{page.name}: mobile navigation toggle must reference the primary nav element.")


# Paid gacha ticket purchases must remain server-priced, authenticated and credited
# only after a matching payment-provider confirmation.
ticket_shop = (ROOT / "gacha-ticket.js").read_text(encoding="utf-8")
ticket_payment = (ROOT / "gacha-ticket-payment-result.js").read_text(encoding="utf-8")
ticket_edge = (ROOT / "supabase" / "functions" / "gacha-ticket-orders" / "index.ts").read_text(encoding="utf-8")
if "cloud.createGachaTicketOrder(packageId,crypto.randomUUID())" not in ticket_shop:
    fail("Ticket shop must create a server-side order before requesting payment.")
if 'fetch("https://api.tosspayments.com/v1/payments/confirm"' not in ticket_edge:
    fail("Ticket checkout must verify payment with Toss on the server.")
if 'admin.rpc("credit_gacha_tickets"' not in ticket_edge or "confirmGachaTicketPayment" not in ticket_payment:
    fail("Ticket balance may only be credited after server-side payment confirmation.")
if 'id="paidDraw10"' not in (ROOT / "gacha.html").read_text(encoding="utf-8") or "p_draw_count not in (1,10)" not in (ROOT / "supabase" / "migrations" / "20261229120000_gacha_ticket_packages_bulk_draw.sql").read_text(encoding="utf-8"):
    fail("Paid gacha must expose only the supported atomic 1-draw and 10-draw options.")


# Ticket package identity must be validated on the server, not inferred from
# a mutable browser label or a malformed manager setting.
ticket_admin = (ROOT / "supabase" / "functions" / "admin-users" / "index.ts").read_text(encoding="utf-8")
for expected in ('{id:"ticket_1",tickets:1}', '{id:"ticket_5",tickets:5}', '{id:"ticket_10",tickets:10}'):
    if expected not in ticket_admin.replace(" ", ""):
        fail(f"Manager must preserve the fixed ticket package identity: {expected}")
for required in ('{ id: "ticket_1", tickets: 1 }', '{ id: "ticket_5", tickets: 5 }', '{ id: "ticket_10", tickets: 10 }',
                 'settings?.gacha_ticket_packages === undefined', 'if (!Array.isArray(settings.gacha_ticket_packages)) return [];',
                 'matches.length !== 1', 'Number(item.tickets) !== spec.tickets',
                 '!Number.isSafeInteger(price)', 'item.active !== true'):
    if required not in ticket_edge:
        fail(f"Ticket checkout server is missing strict package validation: {required}")
if 'const count=Number(item.tickets),price=Number(item.price_krw);' not in ticket_shop or 'money(price)' not in ticket_shop:
    fail("Member ticket package cards must display the exact server-returned ticket quantity and price.")
if "let checkoutInProgress=false;" not in ticket_shop or "button.disabled=checkoutInProgress" not in ticket_shop:
    fail("Ticket package checkout must prevent simultaneous package orders.")
for required in ('package_id,package_name,ticket_count,total_amount_krw',
                 'existing.package_id !== selected.id',
                 'Number(existing.ticket_count) !== selected.tickets',
                 'Number(existing.total_amount_krw) !== selected.price_krw',
                 'insertError?.code === "23505"',
                 'Number(raced.ticket_count) === selected.tickets',
                 'Number(raced.total_amount_krw) === selected.price_krw'):
    if required not in ticket_edge:
        fail(f"Ticket order idempotency must be bound to the selected package: {required}")


if ERRORS:
    print("\n".join(ERRORS))
    sys.exit(1)
print(f"MOAMOA release validation passed: {len(pages)} HTML pages, {len(nav_signatures)} core navigation layouts, manifest and offline shell.")
