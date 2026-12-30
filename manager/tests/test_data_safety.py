import json
import re
import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import services
from services import AdminUsersService, SettingsStore, ensure_public_supabase_key, analyze_activity_anomalies, merge_operational_logs, summarize_error_logs, compare_restore_records, summarize_error_trend, inspect_backup_integrity, summarize_admin_workload, explain_admin_error, build_operational_alerts, latest_workflow_run, build_order_export_rows, build_inventory_alerts, build_inventory_export_rows, build_product_catalog_export_rows, build_sales_export_rows, build_supplier_settlement_export_rows, calculate_member_tier


class DummyStore:
    pass


def record(user_id):
    return {"user_id": user_id, "payload": {"items": []}}





class HomepageArtworkLoadingTests(unittest.TestCase):
    def test_above_the_fold_artwork_uses_eager_loading(self):
        root=Path(__file__).resolve().parents[2]
        html=(root/"index.html").read_text(encoding="utf-8")
        for artwork_class in ("new-character-slot","gift-art-slot"):
            match=re.search(r'<img[^>]*class="[^"]*' + re.escape(artwork_class) + r'[^"]*"[^>]*>',html)
            self.assertIsNotNone(match,artwork_class)
            self.assertIn('loading="eager"',match.group(0),artwork_class)
        rank=re.findall(r'<div class="home-art-slot rank-art"><img[^>]*>',html)
        self.assertEqual(len(rank),3)
        self.assertTrue(all('loading="eager"' in item for item in rank))


class CloudSyncCharacterIdTests(unittest.TestCase):
    def test_cloud_owned_characters_accept_future_safe_ids(self):
        root=Path(__file__).resolve().parents[2]
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        app=(root/"app.js").read_text(encoding="utf-8")
        self.assertIn('const validCharacterId=x=>typeof x==="string"&&/^[a-zA-Z0-9_-]{1,60}$/.test(x);',cloud)
        self.assertIn('filter(validCharacterId)',cloud)
        self.assertNotIn("validIds",cloud)
        self.assertIn("/^[a-zA-Z0-9_-]{1,60}$/.test(x)",app)


class ProgramCharacterRegistrationTests(unittest.TestCase):
    def test_new_program_characters_flow_into_database_and_frontend_catalogues(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"admin-users"/"index.ts").read_text(encoding="utf-8")
        migration=(root/"supabase"/"migrations"/"20261228065000_fix_character_catalog_sync_update_guard.sql").read_text(encoding="utf-8")
        app=(root/"app.js").read_text(encoding="utf-8")
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        self.assertIn('character_id="custom_"+digest',manager)
        self.assertIn('"characters":characters',manager)
        self.assertIn('admin.rpc("sync_moamoa_character_catalog",{p_characters:settings.characters})',edge)
        self.assertIn('insert into private.moamoa_character_catalog(character_id, animal_group, is_active)',migration)
        self.assertIn('on conflict (character_id) do update',migration)
        self.assertIn('settings.characters',app)
        self.assertIn('people.push(person)',app)
        self.assertIn('client.rpc("get_available_character_catalog")',cloud)
        self.assertIn('row.character_id',cloud)

    def test_future_program_ids_are_not_limited_to_a_built_in_character_list(self):
        root=Path(__file__).resolve().parents[2]
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        tests=(root/"manager"/"tests"/"test_data_safety.py").read_text(encoding="utf-8")
        self.assertIn('const validCharacterId=x=>typeof x==="string"&&/^[a-zA-Z0-9_-]{1,60}$/.test(x);',cloud)
        self.assertNotIn("validIds",cloud)
        self.assertIn("test_new_program_characters_flow_into_database_and_frontend_catalogues",tests)


class HomepageAuthAndProfileTests(unittest.TestCase):
    def test_guest_and_member_states_follow_resolved_auth_events(self):
        root=Path(__file__).resolve().parents[2]
        html=(root/"index.html").read_text(encoding="utf-8")
        app=(root/"app.js").read_text(encoding="utf-8")
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        self.assertIn('home-auth-pending',html)
        self.assertIn('document.addEventListener("moamoa:auth-session"',html)
        self.assertIn('body.classList.toggle("home-signed-out",!user)',html)
        self.assertIn('document.dispatchEvent(new CustomEvent("moamoa:auth-session"',cloud)
        self.assertIn('homeProfileLinks.hidden=!user',app)
        self.assertIn('homeCta.href=user?\'gacha.html\':\'auth.html\'',app)

    def test_profile_picker_only_offers_owned_characters_with_profile_art(self):
        root=Path(__file__).resolve().parents[2]
        app=(root/"app.js").read_text(encoding="utf-8")
        self.assertIn('const owned=loadLocalData().owned',app)
        self.assertIn('people.filter(person=>owned.includes(person.id)',app)
        self.assertIn('!!avatarFor(person.id)',app)
        self.assertIn('api.auth.updateUser({data:{moamoa_avatar_character_id:reset?null:selectedAvatarId}})',app)
        self.assertIn('MOAMOA_PROFILE_CHARACTER_ART',app)
        self.assertIn('MOAMOA_PROFILE_DEFAULT_AVATAR',app)


class HomepageRankingArtworkTests(unittest.TestCase):
    def test_selected_character_artwork_is_not_overwritten_by_legacy_rank_uploads(self):
        root=Path(__file__).resolve().parents[2]
        ranking=(root/"home-ranking.js").read_text(encoding="utf-8")
        design=(root/"site-design.js").read_text(encoding="utf-8")
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        self.assertIn("safeImage(character.image_url)||safeImage(character.img)",ranking)
        self.assertNotIn("rankArtwork",ranking)
        self.assertNotIn('".rankitems > div:nth-child(1) img"',design)
        self.assertNotIn('".rankitems > div:nth-child(2) img"',design)
        self.assertNotIn('".rankitems > div:nth-child(3) img"',design)
        self.assertIn("getSettings:()=>activeSiteSettings",design)
        self.assertIn("window.MOAMOA_SITE_DESIGN?.getSettings?.()",ranking)
        self.assertNotIn('("rank_1","인기 캐릭터 TOP 3',manager)
        self.assertNotIn('("rank_2","인기 캐릭터 TOP 3',manager)
        self.assertNotIn('("rank_3","인기 캐릭터 TOP 3',manager)


class GachaTicketPackageManagerTests(unittest.TestCase):
    def test_manager_edits_ticket_package_prices_and_sale_states(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"admin-users"/"index.ts").read_text(encoding="utf-8")
        self.assertIn('self.design_gacha_ticket_packages={}',manager)
        for package_id,ticket_count,price in (("ticket_1",1,1000),("ticket_5",5,4500),("ticket_10",10,8000)):
            self.assertIn(f'("{package_id}","뽑기권 {ticket_count}장",{ticket_count},{price})',manager)
        self.assertIn('"gacha_ticket_packages":gacha_ticket_packages',manager)
        self.assertIn('settings.gacha_ticket_packages',edge)
        self.assertIn('ticket_10',edge)
        self.assertIn('price_krw',edge)

    def test_ticket_wallet_supports_atomic_ten_draws_and_payment_credit(self):
        root=Path(__file__).resolve().parents[2]
        migration=(root/"supabase"/"migrations"/"20261229120000_gacha_ticket_packages_bulk_draw.sql").read_text(encoding="utf-8")
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        self.assertIn("public.draw_paid_characters",migration)
        self.assertIn("p_draw_count not in (1,10)",migration)
        self.assertIn("public.credit_gacha_tickets",migration)
        self.assertIn("moamoa_gacha_ticket_orders",migration)
        self.assertIn("drawPaidCharacters",cloud)


    def test_ticket_checkout_uses_server_price_and_verifies_payment_before_credit(self):
        root=Path(__file__).resolve().parents[2]
        shop=(root/"gacha-ticket.js").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"gacha-ticket-orders"/"index.ts").read_text(encoding="utf-8")
        self.assertIn("cloud.createGachaTicketOrder(packageId,crypto.randomUUID())",shop)
        self.assertIn("amount:{currency:\"KRW\",value:Number(order.total_amount_krw)}",shop)
        self.assertIn('fetch("https://api.tosspayments.com/v1/payments/confirm"',edge)
        self.assertIn('Number(payment.totalAmount) !== amount',edge)
        self.assertIn('.eq("order_number", orderId).eq("user_id", user.id)',edge)
        self.assertIn('admin.rpc("credit_gacha_tickets"',edge)
        self.assertNotIn("credit_gacha_tickets",shop)

    def test_ticket_shop_and_payment_return_are_connected(self):
        root=Path(__file__).resolve().parents[2]
        page=(root/"gacha.html").read_text(encoding="utf-8")
        shop=(root/"gacha-ticket.js").read_text(encoding="utf-8")
        result=(root/"gacha-ticket-payment-result.js").read_text(encoding="utf-8")
        self.assertIn('id="ticketPackages"',page)
        self.assertIn('id="ticket-charge"',page)
        self.assertIn('src="gacha-ticket.js?v=',page)
        self.assertIn('successUrl:new URL("gacha-ticket-payment-result.html",location.href).href',shop)
        self.assertIn("confirmGachaTicketPayment",result)
        self.assertIn("result.remaining_tickets",result)

    def test_single_and_ten_draw_controls_are_wired_to_atomic_server_draw(self):
        root=Path(__file__).resolve().parents[2]
        page=(root/"gacha.html").read_text(encoding="utf-8")
        app=(root/"app.js").read_text(encoding="utf-8")
        cloud=(root/"cloud-sync.js").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"gacha-ticket-orders"/"index.ts").read_text(encoding="utf-8")
        self.assertIn('id="paidDraw10"',page)
        self.assertIn("drawPaidCharacters(selectedGachaMode==='animal'?selectedGachaAnimal:'전체',10)",app)
        self.assertIn("revealDrawResults((result.characters||[]).map",app)
        self.assertIn("draw_count:count",cloud)
        self.assertIn('drawCount = Number(body.draw_count)',edge)
        self.assertIn('admin.rpc("draw_paid_characters"',edge)


class HomepageIconEditorTests(unittest.TestCase):
    def test_icon_library_refreshes_menu_and_homepage_slot_selectors(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        design=(root/"site-design.js").read_text(encoding="utf-8")
        homepage=(root/"index.html").read_text(encoding="utf-8")
        expected={
            "hero_cta","new_heading","new_button","rank_heading","gacha_heading",
            "gacha_button","goods_heading","goods_more","season_heading","season_button",
        }
        for slot in expected:
            self.assertIn(f'("{slot}",',manager)
            self.assertIn(f'data-moa-icon-slot="{slot}"',homepage)
        self.assertIn('getattr(self,"design_home_icon_keys",{}).values()',manager)
        self.assertIn('document.querySelectorAll("[data-moa-icon-slot]")',design)
        self.assertIn('homeIconMap[node.getAttribute("data-moa-icon-slot")]',design)


class UnifiedAuditTimelineTests(unittest.TestCase):
    def test_admin_events_are_not_duplicated_in_member_stream(self):
        merged=merge_operational_logs({
            "member":[
                {"email":"admin@example.com","action":"상품 수정","details":{"actor":"admin"},"created_at":"2026-01-02T00:00:00Z"},
                {"email":"member@example.com","action":"로그인","details":{},"created_at":"2026-01-01T00:00:00Z"},
            ],
            "admin":[
                {"email":"admin@example.com","action":"상품 수정","details":{"actor":"admin"},"created_at":"2026-01-02T00:00:00Z"}
            ]
        })
        self.assertEqual(len(merged),2)
        self.assertEqual([row["category"] for row in merged],["관리자 작업","회원 활동"])


class MemberOrderExportTests(unittest.TestCase):
    def test_counts_only_confirmed_purchase_statuses(self):
        rows=services.build_member_order_export_rows([
            {"order_number":"A-1","status":"paid","total_amount_krw":12000,"items":[{"name":"토리 키링"}]},
            {"order_number":"A-2","status":"delivered","total_amount_krw":8000},
            {"order_number":"A-3","status":"cancelled","total_amount_krw":50000},
            {"order_number":"A-4","status":"pending_payment","total_amount_krw":30000},
        ])
        self.assertEqual(rows[1],["조회 주문 수","4"])
        self.assertEqual(rows[2],["확정 구매 주문 수","2"])
        self.assertEqual(rows[3],["확정 구매액(원)","20000"])
        self.assertEqual(rows[-4][0],"A-1")

    def test_sanitizes_untrusted_cells_and_handles_bad_amounts(self):
        rows=services.build_member_order_export_rows([
            {"order_number":"=CMD()","status":"paid","total_amount_krw":"bad",
             "items":[{"name":"@unsafe"}],"tracking_number":"+123"}
        ])
        self.assertEqual(rows[-1][0],"'=CMD()")
        self.assertEqual(rows[-1][2],"'@unsafe")
        self.assertEqual(rows[-1][3],"0")
        self.assertEqual(rows[-1][5],"'+123")


class MemberTierTests(unittest.TestCase):
    def test_lifetime_spend_tiers_and_progress(self):
        self.assertEqual(calculate_member_tier(0)["tier"],"일반")
        self.assertEqual(calculate_member_tier(50000)["tier"],"실버")
        self.assertEqual(calculate_member_tier(150000)["tier"],"골드")
        self.assertEqual(calculate_member_tier(300000)["tier"],"VIP")
        self.assertEqual(calculate_member_tier(120000)["remaining"],30000)
        self.assertIsNone(calculate_member_tier(300000)["next_tier"])


class InventoryAlertTests(unittest.TestCase):
    def test_flags_active_zero_and_low_stock_products(self):
        alerts=build_inventory_alerts([
            {"id":"1","name":"품절","stock_quantity":0,"is_active":True},
            {"id":"2","name":"부족","stock_quantity":5,"is_active":True},
            {"id":"3","name":"정상","stock_quantity":6,"is_active":True},
            {"id":"4","name":"판매중지","stock_quantity":0,"is_active":False},
        ])
        self.assertEqual([row["name"] for row in alerts],["품절","부족"])
        self.assertEqual([row["level"] for row in alerts],["품절","재고 부족"])

    def test_ignores_malformed_stock_and_clamps_threshold(self):
        alerts=build_inventory_alerts([
            {"name":"잘못된 재고","stock_quantity":"bad","is_active":True},
            {"name":"재고 있음","stock_quantity":1,"is_active":True},
        ],-10)
        self.assertEqual(alerts,[])


class ProductProfitabilityReportTests(unittest.TestCase):
    def test_classifies_margin_and_missing_cost(self):
        rows=services.build_product_profitability_rows([
            {"sku":"GOOD","name":"양호","price_krw":10000,"supplier_cost_krw":6000,"is_active":True},
            {"sku":"LOW","name":"저마진","price_krw":10000,"supplier_cost_krw":8500,"is_active":True},
            {"sku":"LOSS","name":"적자","price_krw":5000,"supplier_cost_krw":6000,"is_active":True},
            {"sku":"MISS","name":"원가 없음","price_krw":10000,"supplier_cost_krw":0,"is_active":False},
        ])
        self.assertEqual([row[-1] for row in rows[1:]],["양호","마진 주의","단위 적자","원가 미등록"])
        self.assertEqual(rows[1][6:9],["4000","40.0","66.7"])
        self.assertEqual(rows[3][6:9],["-1000","-20.0","-16.7"])
        self.assertEqual(rows[4][6:9],["","",""])

    def test_sanitizes_untrusted_text_and_handles_invalid_numbers(self):
        rows=services.build_product_profitability_rows([{"sku":"=CMD()","name":"@unsafe","price_krw":"bad","supplier_cost_krw":"invalid","is_active":True},None])
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][0:2],["'=CMD()","'@unsafe"])
        self.assertEqual(rows[1][-1],"원가 미등록")


class OrderAttentionAlertTests(unittest.TestCase):
    def test_flags_stale_payment_preparation_and_missing_tracking(self):
        now=datetime(2026,12,17,12,tzinfo=timezone.utc)
        alerts=services.build_order_attention_alerts([
            {"id":"1","order_number":"MOA-1","status":"pending_payment","created_at":"2026-12-16T10:00:00Z"},
            {"id":"2","order_number":"MOA-2","status":"paid","created_at":"2026-12-16T10:00:00Z"},
            {"id":"3","order_number":"MOA-3","status":"preparing","created_at":"2026-12-15T10:00:00Z"},
            {"id":"4","order_number":"MOA-4","status":"shipped","created_at":"2026-12-17T10:00:00Z","tracking_number":""},
            {"id":"5","order_number":"MOA-5","status":"delivered","created_at":"2026-12-01T10:00:00Z"},
            {"id":"6","order_number":"MOA-6","status":"shipped","created_at":"bad-date","tracking_number":"123"},
        ],now)
        self.assertEqual([item["order_id"] for item in alerts],["1","2","3","4"])
        self.assertIn("운송장",alerts[-1]["reason"])

    def test_does_not_alert_recent_or_invalid_orders(self):
        now=datetime(2026,12,17,12,tzinfo=timezone.utc)
        self.assertEqual(services.build_order_attention_alerts([
            {"status":"paid","created_at":"2026-12-17T11:00:00Z"},
            None,{"status":"paid","created_at":"invalid"},
        ],now),[])


class SalesAndInventoryExportTests(unittest.TestCase):
    def test_product_catalog_export_includes_supplier_margin_and_sanitizes_formula_cells(self):
        rows=build_product_catalog_export_rows([
            {"sku":"=SKU","name":"@Case","category":"+악세서리","price_krw":12000,"stock_quantity":4,
             "supplier_id":"supplier-1","supplier_sku":"-POD-1","supplier_cost_krw":5000,
             "image_url":"https://example.com/image.webp","gallery_urls":["https://example.com/2.webp"],
             "option_groups":[{"name":"색상"}],"description":"=HYPERLINK()","is_active":True},
            {"sku":"OK","name":"정상","price_krw":1000,"supplier_cost_krw":1500,"is_active":False}
        ],[{"id":"supplier-1","name":"=공급업체"}])
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[1][0:3],["'=SKU","'@Case","'+악세서리"])
        self.assertEqual(rows[1][6],"'=공급업체")
        self.assertEqual(rows[1][7], "'-POD-1")
        self.assertEqual(rows[1][9],"7000")
        self.assertEqual(rows[1][-1],"'=HYPERLINK()")
        self.assertEqual(rows[1][12:14],["1","1"])
        self.assertEqual(rows[2][9],"-500")
        self.assertEqual(rows[2][10],"판매 중지")

    def test_inventory_export_only_contains_restock_alerts_and_sanitizes_cells(self):
        rows=build_inventory_export_rows([
            {"sku":"=1+1","name":"@unsafe","stock_quantity":0,"is_active":True},
            {"sku":"OK","name":"정상","stock_quantity":30,"is_active":True},
        ])
        self.assertEqual(len(rows),2); self.assertEqual(rows[1],["'=1+1","'@unsafe","0","품절"])
    def test_sales_export_contains_monthly_settlement_daily_and_product_rows_with_safe_text(self):
        rows=build_sales_export_rows({
            "from_date":"2026-11-01","to_date":"2026-11-30","total_sales":5000,
            "monthly":[{"month":"2026-11","order_count":2,"sales":5000,"supplier_cost_known":1000,
                "shipping_cost":300,"payment_fees":100,"other_costs":50,"provisional_remaining":3550,
                "orders_without_expenses":1,"missing_supplier_cost_jobs":1}],
            "orders":[{"order_number":"=MOA-1","created_at":"2026-11-30","customer_name":"@customer",
                "total_amount_krw":5000,"supplier_cost_known_krw":1000,"shipping_cost_krw":300,
                "payment_fee_krw":100,"other_cost_krw":50,"recorded_expense":True,
                "supplier_cost_missing_jobs":1,"note":"+memo"}],
            "daily":[{"date":"2026-11-30","order_count":2,"sales":5000}],
            "products":[{"name":"=CMD()","sku":"+SKU","quantity":3,"sales":4500}]})
        self.assertIn(["일자별","2026-11-30","2","5000"],rows)
        self.assertIn(["상품별","'=CMD()","'+SKU","3","4500"],rows)
        self.assertIn(["2026-11","2","5000","1000","300","100","50","3550","1","1"],rows)
        order_rows=[row for row in rows if row and row[0]=="주문"]
        self.assertEqual(len(order_rows),1)
        self.assertEqual(order_rows[0][1],"'=MOA-1")
        self.assertEqual(order_rows[0][3],"'@customer")
        self.assertEqual(order_rows[0][-1], "'+memo")

    def test_supplier_settlement_export_includes_balances_and_sanitizes_payment_notes(self):
        rows=build_supplier_settlement_export_rows({
            "suppliers":[{"supplier_name":"=Vendor","job_count":2,"order_count":1,"payable_krw":5000,"paid_krw":2000,"unpaid_krw":3000,"missing_cost_jobs":1}],
            "jobs":[{"supplier_name":"@Vendor","order_number":"=MOA-2","product_name":"+Case","quantity":2,"status":"producing","payable_krw":5000,"paid_krw":2000,"unpaid_krw":3000}],
            "payments":[{"paid_at":"2026-12-01","supplier_name":"=Vendor","order_number":"MOA-2","product_name":"Case","amount_krw":2000,"payment_reference":"+TXN","note":"@memo"}]})
        self.assertIn(["'=Vendor","2","1","5000","2000","3000","1"],rows)
        job_rows=[row for row in rows if row and row[0]=="작업"]
        self.assertEqual(job_rows[0][1],"'@Vendor")
        self.assertEqual(job_rows[0][2],"'=MOA-2")
        payment_rows=[row for row in rows if row and row[0]=="지급"]
        self.assertEqual(payment_rows[0][6], "'+TXN")
        self.assertEqual(payment_rows[0][7], "'@memo")

    def test_supplier_settlement_csv_includes_monthly_summary(self):
        rows=build_supplier_settlement_export_rows({"monthly":[{"month":"2026-11","supplier_name":"Vendor",
            "payable_krw":10000,"paid_krw":3000,"unpaid_krw":7000,"overdue_krw":1000,"job_count":2}]})
        self.assertIn(["월별","2026-11","Vendor","10000","3000","7000","1000","2"],rows)

    def test_supplier_settlement_csv_includes_due_date_and_overdue_age(self):
        rows=build_supplier_settlement_export_rows({"jobs":[{"supplier_name":"Vendor","order_number":"MOA-1",
            "product_name":"Case","quantity":1,"status":"delivered","payable_krw":1000,"paid_krw":0,
            "unpaid_krw":1000,"due_date":"2026-11-20","days_overdue":11}]})
        header=next(row for row in rows if row and row[0]=="작업별 정산")
        self.assertIn("지급 기한",header)
        job=next(row for row in rows if row and row[0]=="작업")
        self.assertEqual(job[-2:],[ "2026-11-20","11"])

class OrderExportSafetyTests(unittest.TestCase):
    def test_builds_export_and_neutralizes_spreadsheet_formulas(self):
        rows=build_order_export_rows([{
            "order_number":"MOA-1","customer_name":"=HYPERLINK(\"https://bad\")",
            "customer_email":"+cmd|'/C calc'!A0","customer_phone":"010-0000-0000",
            "shipping_address":"@SUM(1,1)","items":[{"name":"-상품","quantity":2}],
            "total_amount_krw":1200,"status":"paid","payment_status":"paid"
        }])
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0][0],"주문번호")
        self.assertTrue(rows[1][2].startswith("'="))
        self.assertTrue(rows[1][3].startswith("'+"))
        self.assertTrue(rows[1][5].startswith("'@"))
        self.assertIn("-상품 x 2",rows[1][8])
        self.assertTrue(rows[1][8].startswith("'"))
        self.assertEqual(rows[1][9],"1200")

    def test_ignores_malformed_order_rows(self):
        self.assertEqual(len(build_order_export_rows([None, "bad"])),1)


class SupabaseClientKeySafetyTests(unittest.TestCase):
    def _jwt(self, role):
        import base64
        header=base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
        payload=base64.urlsafe_b64encode(json.dumps({"role":role}).encode()).decode().rstrip("=")
        return header+"."+payload+".signature"

    def test_accepts_legacy_anon_jwt_and_publishable_key(self):
        self.assertEqual(ensure_public_supabase_key(self._jwt("anon")),self._jwt("anon"))
        self.assertEqual(ensure_public_supabase_key("sb_publishable_example"),"sb_publishable_example")

    def test_rejects_service_role_jwt(self):
        with self.assertRaisesRegex(RuntimeError,"service_role"):
            ensure_public_supabase_key(self._jwt("service_role"))

    def test_rejects_new_secret_key_prefix(self):
        with self.assertRaisesRegex(RuntimeError,"Secret Key"):
            ensure_public_supabase_key("sb_secret_example")

    def test_rejects_empty_key(self):
        with self.assertRaises(RuntimeError):
            ensure_public_supabase_key("  ")

    def test_settings_store_never_persists_server_only_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"settings.json"
            with patch("services.config_path",return_value=path):
                store=SettingsStore()
                with self.assertRaisesRegex(RuntimeError,"service_role"):
                    store.save({"supabase_anon_key":self._jwt("service_role")})
                self.assertFalse(path.exists())
                store.save({"supabase_anon_key":"sb_publishable_example"})
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["supabase_anon_key"],"sb_publishable_example")

class ErrorFingerprintTests(unittest.TestCase):
    def test_groups_dynamic_email_and_numeric_values(self):
        rows = [
            {"source": "admin-api", "message": "User a@example.com failed with code 401 for id 12345",
             "created_at": "2026-11-29T10:00:00+09:00"},
            {"source": "admin-api", "message": "User b@example.com failed with code 401 for id 67890",
             "created_at": "2026-11-29T11:00:00+09:00"},
        ]
        summaries = summarize_error_logs(rows)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["count"], 2)
        self.assertIn("<email>", summaries[0]["fingerprint"])
        self.assertIn("<n>", summaries[0]["fingerprint"])

    def test_keeps_different_sources_separate_and_ignores_bad_rows(self):
        rows = [None, {"source": "api-a", "message": "request failed"},
                {"source": "api-b", "message": "request failed"},
                {"source": "api-a", "message": ""}]
        summaries = summarize_error_logs(rows)
        self.assertEqual(len(summaries), 2)
        self.assertEqual({item["source"] for item in summaries}, {"api-a", "api-b"})

    def test_summary_limit_is_bounded(self):
        rows = [{"source": f"source-{i}", "message": f"error-{i}"} for i in range(120)]
        self.assertEqual(len(summarize_error_logs(rows, 500)), 100)


class UnifiedOperationalLogTests(unittest.TestCase):
    def test_merges_sources_newest_first_and_normalizes_fields(self):
        sources = {
            "member": [{"created_at": "2026-11-29T10:45:00+09:00",
                        "email": "member@example.com", "action": "로그인"}],
            "error": [{"created_at": "2026-11-29T01:30:00Z",
                       "source": "manager", "message": "Timeout", "details": {"code": 500}}],
            "admin": [{"created_at": "2026-11-29T11:00:00+09:00",
                       "email": "admin@example.com", "action": "회원 차단",
                       "details": {"admin_role": "super_admin"}}],
            "local_security": [{"created_at": "2026-11-29T09:00:00+09:00",
                                "email": "admin@example.com", "result": "실패",
                                "reason": "인증 실패"}],
        }
        rows = merge_operational_logs(sources)
        self.assertEqual([row["category"] for row in rows],
                         ["관리자 작업", "회원 활동", "시스템 오류", "로컬 보안"])
        self.assertEqual(rows[0]["actor"], "admin@example.com")
        self.assertEqual(rows[2]["action"], "Timeout")

    def test_ignores_malformed_source_rows(self):
        rows = merge_operational_logs({"member": [None, "bad", {"action": "unknown"}]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "회원 활동")


class ActivityAnomalyTests(unittest.TestCase):
    def test_repeated_logins_within_window_are_flagged(self):
        rows = [
            {"email": "member@example.com", "action": "로그인 성공",
             "created_at": f"2026-11-29T10:{minute:02d}:00+09:00"}
            for minute in range(8)
        ]
        alerts = analyze_activity_anomalies(rows)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["kind"], "반복 로그인")
        self.assertEqual(alerts[0]["count"], 8)

    def test_normal_activity_and_invalid_timestamps_are_not_flagged(self):
        rows = [
            {"email": "member@example.com", "action": "로그인 성공",
             "created_at": f"2026-11-29T10:{minute * 5:02d}:00+09:00"}
            for minute in range(5)
        ]
        rows.append({"email": "bad@example.com", "action": "로그인", "created_at": "invalid"})
        self.assertEqual(analyze_activity_anomalies(rows), [])

    def test_repeated_signups_are_flagged_as_advisory(self):
        rows = [
            {"email": "repeat@example.com", "action": "회원가입",
             "created_at": f"2026-11-29T10:0{minute}:00+09:00"}
            for minute in range(3)
        ]
        alerts = analyze_activity_anomalies(rows)
        self.assertEqual(alerts[0]["kind"], "짧은 시간 내 반복 가입")
        self.assertEqual(alerts[0]["count"], 3)


class RestoreImpactPreviewTests(unittest.TestCase):
    def test_classifies_new_changed_unchanged_and_current_only(self):
        current = [{"user_id": "same", "payload": {"value": 1}},
                   {"user_id": "change", "payload": {"value": 1}},
                   {"user_id": "keep", "payload": {"value": 9}}]
        incoming = [{"user_id": "same", "payload": {"value": 1}},
                    {"user_id": "change", "payload": {"value": 2}},
                    {"user_id": "new", "payload": {"value": 3}}]
        result = compare_restore_records(current, incoming)
        self.assertEqual(result, {"added": 1, "changed": 1, "unchanged": 1,
                                  "current_only": 1, "current_count": 3,
                                  "incoming_count": 3})

    def test_preview_does_not_mutate_source_records(self):
        current = [record("member-1")]
        incoming = [record("member-2")]
        before_current = json.loads(json.dumps(current))
        before_incoming = json.loads(json.dumps(incoming))
        compare_restore_records(current, incoming)
        self.assertEqual(current, before_current)
        self.assertEqual(incoming, before_incoming)

class RestorePreflightTests(unittest.TestCase):
    def setUp(self):
        self.service = AdminUsersService({}, DummyStore())
        self.calls = []
        self.service.request = lambda payload: self._capture(payload)

    def _capture(self, payload):
        self.calls.append(payload)
        return {"restored": len(payload["records"])}

    def test_invalid_late_record_causes_no_server_write(self):
        rows = [record("member-1"), record("member-2"), {"user_id": "", "payload": {}}]
        with self.assertRaisesRegex(RuntimeError, "3번째 데이터"):
            self.service.restore_data(rows)
        self.assertEqual(self.calls, [])

    def test_duplicate_ids_cause_no_server_write(self):
        with self.assertRaisesRegex(RuntimeError, "중복 회원 ID"):
            self.service.restore_data([record("same"), record("same")])
        self.assertEqual(self.calls, [])

    def test_records_are_split_into_bounded_batches(self):
        result = self.service.restore_data([record(f"member-{i}") for i in range(501)])
        self.assertEqual(result["restored"], 501)
        self.assertEqual([len(x["records"]) for x in self.calls], [500, 1])

    def test_empty_restore_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "1~50,000건"):
            self.service.restore_data([])
        self.assertEqual(self.calls, [])

    def test_oversized_single_record_is_rejected_before_server_write(self):
        oversized = {"user_id": "large", "payload": {"blob": "x" * 4_000_000}}
        with self.assertRaisesRegex(RuntimeError, "요청 안전 크기 제한"):
            self.service.restore_data([oversized])
        self.assertEqual(self.calls, [])


class MemberActivityHistoryServiceTests(unittest.TestCase):
    def test_member_activity_history_uses_selected_member_id(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"logs":[{"action":"로그인"}]}
        result=service.list_member_activity_logs("member-uuid")
        self.assertEqual(result,[{"action":"로그인"}])
        self.assertEqual(calls,[{"action":"list_member_activity_logs","user_id":"member-uuid"}])


class AtomicWriteTests(unittest.TestCase):
    def test_atomic_json_write_creates_valid_json(self):
        store = SettingsStore()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            store._atomic_write_json(path, {"safe": True, "count": 3})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                             {"safe": True, "count": 3})
            self.assertEqual(list(Path(folder).glob("*.tmp")), [])


class SiteDesignRevisionHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/"MOAMOA Manager"
        self.root.mkdir()
        self.store=SettingsStore()
        self.patch_config=patch.object(services,"config_path",return_value=self.root/"settings.json")
        self.patch_config.start()
        self.addCleanup(self.patch_config.stop)

    def test_design_revisions_are_saved_newest_first_and_capped_at_twenty(self):
        for index in range(25):
            self.store.save_site_design_revision({"hero":{"title":f"버전 {index}"}},f"저장 {index}")
        rows=self.store.load_site_design_revisions()
        self.assertEqual(len(rows),20)
        self.assertEqual(rows[0]["settings"]["hero"]["title"],"버전 24")
        self.assertEqual(rows[-1]["settings"]["hero"]["title"],"버전 5")

    def test_design_revision_rejects_non_object_and_oversized_payload(self):
        with self.assertRaisesRegex(ValueError,"객체"):
            self.store.save_site_design_revision([])
        with self.assertRaisesRegex(ValueError,"크기"):
            self.store.save_site_design_revision({"data":"x"*150001})

    def test_corrupt_revision_file_returns_empty_history(self):
        (self.root/"site-design-history.json").write_text("{broken",encoding="utf-8")
        self.assertEqual(self.store.load_site_design_revisions(),[])


class BackupRetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "MOAMOA Manager"
        self.root.mkdir()
        self.store = SettingsStore()
        self.patch_config = patch.object(services, "config_path", return_value=self.root / "settings.json")
        self.patch_config.start()
        self.addCleanup(self.patch_config.stop)

    def test_retention_removes_only_expired_auto_backup_files(self):
        backup_dir = self.root / "Backups"
        backup_dir.mkdir()
        expired = backup_dir / "MOAMOA_backup_expired.json"
        recent = backup_dir / "MOAMOA_backup_recent.json"
        manual = backup_dir / "MOAMOA_backup_manual.json"
        outside = self.root / "MOAMOA_backup_outside.json"
        for path in (expired, recent, manual, outside):
            path.write_text("{}", encoding="utf-8")
        old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        new = datetime.now(timezone.utc).isoformat()
        history = [
            {"path": str(expired), "label": "자동 백업", "created_at": old},
            {"path": str(recent), "label": "자동 백업", "created_at": new},
            {"path": str(manual), "label": "수동 백업", "created_at": old},
            {"path": str(outside), "label": "자동 백업", "created_at": old},
        ]
        (self.root / "backup-history.json").write_text(json.dumps(history), encoding="utf-8")
        self.assertEqual(self.store.prune_auto_backups(30), 1)
        self.assertFalse(expired.exists())
        self.assertTrue(recent.exists())
        self.assertTrue(manual.exists())
        self.assertTrue(outside.exists())
        saved = json.loads((self.root / "backup-history.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved), 3)

    def test_invalid_retention_period_is_rejected_without_deleting(self):
        backup_dir = self.root / "Backups"
        backup_dir.mkdir()
        target = backup_dir / "MOAMOA_backup_keep.json"
        target.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "7, 30, 90, 180"):
            self.store.prune_auto_backups(0)
        self.assertTrue(target.exists())

    def test_backup_event_history_is_capped(self):
        for index in range(120):
            self.store.record_backup_event("성공", f"event-{index}")
        rows = self.store.load_backup_events()
        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[0]["message"], "event-119")

    def test_storage_summary_counts_files_and_missing_history(self):
        backup_dir = self.root / "Backups"
        backup_dir.mkdir()
        backup = backup_dir / "MOAMOA_backup_present.json"
        backup.write_text('{"records":[]}', encoding="utf-8")
        missing = backup_dir / "MOAMOA_backup_missing.json"
        history = [
            {"path": str(backup), "label": "수동 백업"},
            {"path": str(missing), "label": "자동 백업"},
        ]
        (self.root / "backup-history.json").write_text(json.dumps(history), encoding="utf-8")
        summary = self.store.backup_storage_summary()
        self.assertEqual(summary["file_count"], 1)
        self.assertEqual(summary["total_bytes"], backup.stat().st_size)
        self.assertEqual(summary["missing_history_files"], 1)
        self.assertIsNotNone(summary["newest_mtime"])




class AdminWorkloadSummaryTests(unittest.TestCase):
    def test_counts_sensitive_actions_by_admin_and_sorts_risk_first(self):
        rows = [
            {"email": "one@example.com", "action": "회원 목록 조회",
             "created_at": "2026-11-30T09:00:00+09:00",
             "details": {"admin_role": "admin"}},
            {"email": "one@example.com", "action": "회원 계정 삭제",
             "created_at": "2026-11-30T09:10:00+09:00",
             "details": {"admin_role": "admin"}},
            {"email": "two@example.com", "action": "공지사항 등록",
             "created_at": "2026-11-30T09:20:00+09:00",
             "details": {"admin_role": "super_admin"}},
            {"email": "two@example.com", "action": "관리자 권한 변경",
             "created_at": "2026-11-30T09:30:00+09:00",
             "details": {"admin_role": "super_admin"}},
        ]
        result = summarize_admin_workload(rows)
        self.assertEqual(result["total_events"], 4)
        self.assertEqual(result["risky_count"], 2)
        self.assertEqual(result["admins"][0]["email"], "one@example.com")
        self.assertEqual(result["admins"][0]["risky_count"], 1)
        self.assertEqual(result["admins"][1]["email"], "two@example.com")

    def test_uses_actor_email_fallback_and_ignores_malformed_rows(self):
        rows = [None, {"action": "회원 차단", "details": {"actor_email": "boss@example.com"},
                       "created_at": "2026-11-30T09:00:00+09:00"}]
        result = summarize_admin_workload(rows)
        self.assertEqual(result["admins"][0]["email"], "boss@example.com")
        self.assertEqual(result["risky_count"], 1)


class ErrorTrendAndBackupIntegrityTests(unittest.TestCase):
    def test_error_trend_includes_zero_days_and_ignores_invalid_timestamps(self):
        rows = [
            {"created_at": "2026-11-29T10:00:00+09:00"},
            {"created_at": "2026-11-27T10:00:00+09:00"},
            {"created_at": "not-a-date"},
        ]
        trend = summarize_error_trend(rows, 4, datetime(2026, 11, 29))
        self.assertEqual([item["date"] for item in trend],
                         ["2026-11-26", "2026-11-27", "2026-11-28", "2026-11-29"])
        self.assertEqual([item["count"] for item in trend], [0, 1, 0, 1])

    def test_backup_integrity_checks_hash_and_duplicate_ids(self):
        records = [{"user_id": "member-1", "payload": {"coins": 10}}]
        canonical = json.dumps(records, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        backup = {"format": "MOAMOA_DATA_BACKUP", "version": 1,
                  "records": records, "sha256": hashlib.sha256(canonical).hexdigest()}
        self.assertTrue(inspect_backup_integrity(backup)["valid"])
        backup["sha256"] = "0" * 64
        self.assertIn("체크섬", inspect_backup_integrity(backup)["reason"])
        backup["records"].append(records[0])
        duplicated = json.dumps(backup["records"], ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8")
        backup["sha256"] = hashlib.sha256(duplicated).hexdigest()
        self.assertIn("중복 회원 ID", inspect_backup_integrity(backup)["reason"])

    def test_legacy_backup_passes_structure_only_without_checksum(self):
        backup = {"format": "MOAMOA_DATA_BACKUP", "version": 1,
                  "records": [{"user_id": "legacy-user", "payload": {"coins": 1}}]}
        result = inspect_backup_integrity(backup)
        self.assertTrue(result["valid"])
        self.assertFalse(result["verified"])
        self.assertIn("구버전", result["reason"])

    def test_backup_integrity_rejects_invalid_record_shape(self):
        records = [{"user_id": "", "payload": {}}]
        canonical = json.dumps(records, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        backup = {"format": "MOAMOA_DATA_BACKUP", "version": 1,
                  "records": records, "sha256": hashlib.sha256(canonical).hexdigest()}
        result = inspect_backup_integrity(backup)
        self.assertFalse(result["valid"])
        self.assertIn("회원 ID", result["reason"])


class OperationalAlertAndGuidanceTests(unittest.TestCase):
    def test_repeated_member_activity_is_included_as_advisory_alert(self):
        rows=[{"email":"repeat@example.com","action":"로그인",
               "created_at":f"2026-11-30T10:{minute:02d}:00+00:00"}
              for minute in range(8)]
        alerts=build_operational_alerts({"member":rows})
        self.assertEqual(len(alerts),1)
        self.assertEqual(alerts[0]["category"],"회원 활동 이상 징후")
        self.assertEqual(alerts[0]["level"],"주의")

    def test_error_guidance_handles_auth_permission_and_rate_limit(self):
        auth=explain_admin_error("관리자 API 오류 HTTP 401")
        forbidden=explain_admin_error("HTTP 403 permission denied")
        limited=explain_admin_error("HTTP 429 rate limit")
        self.assertEqual(auth["category"],"인증")
        self.assertEqual(forbidden["category"],"권한")
        self.assertEqual(limited["category"],"호출 제한")
        self.assertTrue(all(auth["steps"]))

    def test_restore_partial_failure_warns_to_verify_before_retry(self):
        guidance=explain_admin_error("복구 요청 2/3에서 오류 · 앞선 요청으로 500건이 이미 반영됐을 수 있습니다.")
        self.assertIn("기타",guidance["category"])
        self.assertTrue(any("백업" in step for step in guidance["steps"]))

    def test_operational_alerts_include_backup_missing_and_failed_security(self):
        alerts=build_operational_alerts({
            "error":[{"message":"API timeout","source":"admin-users","created_at":"2026-11-30T10:00:00Z"}],
            "security":[{"event_type":"관리자 인증","result":"failed","email":"admin@example.com",
                         "created_at":"2026-11-30T10:01:00Z"}],
            "backup":[{"result":"복구 실패","message":"HTTP 503","created_at":"2026-11-30T10:02:00Z"}],
            "backup_summary":{"file_count":2,"missing_history_files":1}
        })
        self.assertTrue(any(item["category"]=="백업·복구" and item["level"]=="위험" for item in alerts))
        self.assertTrue(any(item["category"]=="백업 저장소" for item in alerts))
        self.assertTrue(any(item["category"]=="보안" for item in alerts))
        self.assertLessEqual(len(alerts),100)

    def test_stale_backup_is_flagged_using_configured_freshness_window(self):
        now=datetime(2026,11,30,12,0,tzinfo=timezone.utc)
        stale_time=(now-timedelta(hours=50)).timestamp()
        alerts=build_operational_alerts({
            "backup_summary":{"file_count":2,"missing_history_files":0,
                              "newest_mtime":stale_time,"stale_after_hours":48}
        },now=now)
        self.assertEqual(len(alerts),1)
        self.assertEqual(alerts[0]["category"],"백업 최신성")
        self.assertIn("약 50.0시간 경과",alerts[0]["detail"])

    def test_recent_backup_does_not_create_freshness_alert(self):
        now=datetime(2026,11,30,12,0,tzinfo=timezone.utc)
        recent_time=(now-timedelta(hours=2)).timestamp()
        alerts=build_operational_alerts({
            "backup_summary":{"file_count":1,"missing_history_files":0,
                              "newest_mtime":recent_time,"stale_after_hours":24}
        },now=now)
        self.assertEqual(alerts,[])

    def test_operational_alert_builder_ignores_malformed_rows(self):
        alerts=build_operational_alerts({"error":[None,{"message":"","source":"-"}],
                                         "backup":[None],"security":"bad"})
        self.assertEqual(alerts,[])


class WorkflowStatusSelectionTests(unittest.TestCase):
    def test_pages_and_quality_workflows_are_selected_independently(self):
        runs=[
            {"name":"Build MOAMOA Manager (Windows)","created_at":"2026-11-30T12:00:00Z","status":"completed"},
            {"name":"pages build and deployment","created_at":"2026-11-30T11:00:00Z","status":"completed"},
            {"name":"MOAMOA Quality Checks","created_at":"2026-11-30T11:30:00Z","status":"completed"},
        ]
        self.assertEqual(latest_workflow_run(runs,"pages")["name"],"pages build and deployment")
        self.assertEqual(latest_workflow_run(runs,"quality")["name"],"MOAMOA Quality Checks")
        self.assertIsNone(latest_workflow_run(runs,"missing"))


class SupplierFulfillmentServiceTests(unittest.TestCase):
    def test_supplier_listing_and_save_use_separate_admin_actions(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"suppliers":[{"id":"supplier-1"}],"saved":True}
        self.assertEqual(service.list_suppliers(),[{"id":"supplier-1"}])
        service.save_supplier({"name":"제작 파트너","order_method":"manual"})
        self.assertEqual(calls[0],{"action":"list_suppliers"})
        self.assertEqual(calls[1],{"action":"save_supplier","name":"제작 파트너","order_method":"manual"})

    def test_fulfillment_status_update_sends_tracking_and_reference(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"updated":True}
        result=service.update_fulfillment_job("job-1","shipped","SUP-100","CJ대한통운","123456789012","출고 완료")
        self.assertTrue(result["updated"])
        self.assertEqual(calls,[{"action":"update_fulfillment_job","id":"job-1","status":"shipped",
                                 "supplier_order_reference":"SUP-100","tracking_company":"CJ대한통운",
                                 "tracking_number":"123456789012","message":"출고 완료"}])
    def test_fulfillment_job_can_assign_supplier_only_when_requested(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"updated":True}
        service.update_fulfillment_job("job-2","awaiting_supplier",supplier_id="supplier-1")
        self.assertEqual(calls[0]["supplier_id"],"supplier-1")
        self.assertEqual(calls[0]["status"],"awaiting_supplier")
        service.update_fulfillment_job("job-2","submitted")
        self.assertNotIn("supplier_id",calls[1])
    def test_fulfillment_history_uses_selected_job_id(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"events":[{"event_type":"queued"}]}
        result=service.list_fulfillment_events("job-3")
        self.assertEqual(result,[{"event_type":"queued"}])
        self.assertEqual(calls,[{"action":"list_fulfillment_events","job_id":"job-3"}])

class CommerceAdminServiceTests(unittest.TestCase):
    def test_product_save_payload_is_forwarded_to_admin_api(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"saved":True}
        product={"sku":"GOODS-01","name":"키링","price_krw":12000,"stock_quantity":4,"is_active":True}
        self.assertTrue(service.save_product(product)["saved"])
        self.assertEqual(calls,[{"action":"save_product",**product}])

    def test_product_image_upload_encodes_file_and_returns_public_url(self):
        import tempfile
        from pathlib import Path
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {
            "uploaded":True,"image_url":"https://example.supabase.co/storage/v1/object/public/moamoa-product-images/products/test.png"}
        with tempfile.TemporaryDirectory() as folder:
            image=Path(folder)/"sample.png"
            image.write_bytes(bytes([137,80,78,71,13,10,26,10])+b"test-image-data")
            url=service.upload_product_image(image)
        self.assertTrue(url.startswith("https://"))
        self.assertEqual(calls[0]["action"],"upload_product_image")
        self.assertEqual(calls[0]["content_type"],"image/png")
        self.assertTrue(calls[0]["file_base64"])

    def test_product_archive_uses_soft_archive_action(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"archived":True}
        service.archive_product("product-id")
        self.assertEqual(calls,[{"action":"archive_product","id":"product-id"}])

    def test_orders_require_paged_server_response(self):
        service=AdminUsersService({},DummyStore())
        service.request=lambda payload: {"orders":[{"id":"order-1"}],"page":2,"perPage":50,"total":51}
        result=service.list_orders_page(2,50,"paid")
        self.assertEqual(result,{"orders":[{"id":"order-1"}],"page":2,"per_page":50,"total":51})

    def test_order_update_never_sends_payment_status(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"updated":True}
        service.update_order("order-id","shipped","CJ","12345","note")
        self.assertEqual(calls,[{"action":"update_order","id":"order-id","status":"shipped",
                                 "tracking_company":"CJ","tracking_number":"12345","admin_note":"note"}])
        self.assertNotIn("payment_status",calls[0])

    def test_orders_page_rejects_missing_total_metadata(self):
        service=AdminUsersService({},DummyStore())
        service.request=lambda payload: {"orders":[],"page":1}
        with self.assertRaisesRegex(RuntimeError,"최신 버전"):
            service.list_orders_page(1,200,"")

    def test_orders_page_sends_requested_page_and_limit(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"orders":[],"page":3,"perPage":200,"total":401}
        result=service.list_orders_page(3,200,"shipped")
        self.assertEqual(calls,[{"action":"list_orders","page":3,"perPage":200,"status":"shipped",
                                  "search":"","from_date":"","to_date":""}])
        self.assertEqual(result["total"],401)

    def test_sales_summary_sends_date_range(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"total_sales":0,"order_count":0}
        service.get_sales_summary("2026-11-01","2026-11-30")
        self.assertEqual(calls,[{"action":"sales_summary","from_date":"2026-11-01","to_date":"2026-11-30"}])

    def test_supplier_settlement_summary_uses_authorized_read_action(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"suppliers":[],"jobs":[],"payments":[]}
        service.get_supplier_settlement_summary()
        self.assertEqual(calls,[{"action":"supplier_settlement_summary"}])

    def test_supplier_payment_records_only_the_requested_completed_transfer(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"saved":True}
        service.record_supplier_payment("job-123",2500,"2026-12-01","TXN-1","정산")
        self.assertEqual(calls,[{"action":"record_supplier_payment","fulfillment_job_id":"job-123",
            "amount_krw":2500,"paid_at":"2026-12-01","payment_reference":"TXN-1","note":"정산"}])

    def test_member_and_product_history_use_distinct_secure_actions(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"orders":[],"logs":[]}
        service.list_member_orders("user-id")
        service.list_product_history("product-id")
        self.assertEqual(calls,[{"action":"list_member_orders","user_id":"user-id"},
                                 {"action":"list_product_history","product_id":"product-id"}])

    def test_orders_page_sends_search_and_date_filters(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"orders":[],"page":1,"perPage":100,"total":0}
        service.list_orders_page(1,100,"paid","홍길동","2026-11-01","2026-11-30")
        self.assertEqual(calls,[{"action":"list_orders","page":1,"perPage":100,"status":"paid",
                                 "search":"홍길동","from_date":"2026-11-01","to_date":"2026-11-30"}])


    def test_supplier_save_includes_api_onboarding_stage(self):
        service=AdminUsersService({},DummyStore())
        calls=[]
        service.request=lambda payload: calls.append(payload) or {"saved":True}
        service.save_supplier({"name":"POD SHOP","integration_status":"applied"})
        self.assertEqual(calls,[{"action":"save_supplier","name":"POD SHOP","integration_status":"applied"}])

class ProductCatalogImportTests(unittest.TestCase):
    def test_import_maps_fields_and_keeps_new_products_inactive(self):
        rows=[{"상품 코드":"MOA-101","상품명":"토리 키링","카테고리":"키링","판매가(원)":"12000",
               "판매 방식":"주문제작","재고":"0","제작업체":"POD SHOP","업체 상품 코드":"POD-1",
               "제작 원가(원)":"4500","대표 이미지 URL":"https://example.com/a.png","상품 설명":"테스트"}]
        products,errors=services.parse_product_catalog_import_rows(rows,[{"id":"supplier-1","name":"POD SHOP"}],[])
        self.assertEqual(errors,[])
        self.assertEqual(products[0]["supplier_id"],"supplier-1")
        self.assertEqual(products[0]["price_krw"],12000)
        self.assertFalse(products[0]["is_active"])
        self.assertEqual(products[0]["fulfillment_mode"],"made_to_order")

    def test_import_rejects_duplicate_skus_and_invalid_image_urls(self):
        base={"상품 코드":"MOA-102","상품명":"상품","카테고리":"기타","판매가(원)":"1000",
              "판매 방식":"재고 판매","재고":"2","제작업체":"미지정","업체 상품 코드":"",
              "제작 원가(원)":"0","대표 이미지 URL":"http://example.com/a.png","상품 설명":""}
        products,errors=services.parse_product_catalog_import_rows([base,dict(base)],[],[])
        self.assertEqual(products,[])
        self.assertEqual(len(errors),2)
        self.assertTrue(any("https://" in error for error in errors))
        self.assertTrue(any("중복" in error for error in errors))

    def test_import_rejects_unknown_supplier_and_more_than_200_rows(self):
        row={"상품 코드":"MOA-103","상품명":"상품","카테고리":"기타","판매가(원)":"1000",
             "판매 방식":"주문제작","재고":"0","제작업체":"없는 업체","업체 상품 코드":"",
             "제작 원가(원)":"0","대표 이미지 URL":"","상품 설명":""}
        products,errors=services.parse_product_catalog_import_rows([row],[],[])
        self.assertEqual(products,[])
        self.assertIn("찾을 수 없거나",errors[0])
        products,errors=services.parse_product_catalog_import_rows([row]*201,[],[])
        self.assertEqual(products,[])
        self.assertIn("최대 200개",errors[0])


if __name__ == "__main__":
    unittest.main()


class HomepageTicketWalletIconSettingsTests(unittest.TestCase):
    def test_homepage_ticket_wallet_has_two_managed_icon_slots(self):
        root = Path(__file__).resolve().parents[1]
        manager_source = (root / "main.py").read_text(encoding="utf-8")
        home_source = (root.parent / "index.html").read_text(encoding="utf-8")
        self.assertIn('("ticket_heading","마이페이지 · 남은 뽑기권 제목")', manager_source)
        self.assertIn('("ticket_charge","마이페이지 · 뽑기권 충전 버튼")', manager_source)
        self.assertIn('data-moa-icon-slot="ticket_heading"', home_source)
        self.assertIn('data-moa-icon-slot="ticket_charge"', home_source)

    def test_ticket_wallet_layout_and_hero_icon_cannot_shrink(self):
        root = Path(__file__).resolve().parents[1]
        home_css = (root.parent / "home.css").read_text(encoding="utf-8")
        self.assertIn("flex-basis:3em!important", home_css)
        self.assertIn("height:clamp(228px,25.5cqw,408px)!important", home_css)
        self.assertIn("overflow:visible!important;gap:12px!important", home_css)


class AdminTicketGrantTests(unittest.TestCase):
    def test_manager_exposes_audited_manual_ticket_grant(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        services_source=(root/"manager"/"services.py").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"admin-users"/"index.ts").read_text(encoding="utf-8")
        migration=(root/"supabase"/"migrations"/"20261229190000_admin_gacha_ticket_grants.sql").read_text(encoding="utf-8")
        self.assertIn('self.button("선택 회원에게 뽑기권 지급",self.grant_member_gacha_tickets,True)',manager)
        self.assertIn('self.admin_users.grant_gacha_tickets',manager)
        self.assertIn('def grant_gacha_tickets(self,user_ids,amount,reason,request_id):',services_source)
        self.assertIn('grant_gacha_tickets: "members_edit"',edge)
        self.assertIn('await audit("뽑기권 무상 지급"',edge)
        self.assertIn("'admin_adjustment'",migration)
        self.assertIn("frompublic,anon,authenticated",migration.replace(" ",""))
        self.assertIn("to service_role",migration)

    def test_manual_ticket_grant_has_bounded_amount_and_reason(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        edge=(root/"supabase"/"functions"/"admin-users"/"index.ts").read_text(encoding="utf-8")
        self.assertIn('getInt(self,"뽑기권 무상 지급","회원 1명당 지급할 뽑기권 수량",1,1,10000,1)',manager)
        self.assertIn('amount < 1 || amount > 10000',edge)
        self.assertIn('reason.length < 2',edge)


class ManagerMemberWorkflowLayoutTests(unittest.TestCase):
    def test_member_tools_are_grouped_by_workflow(self):
        root=Path(__file__).resolve().parents[1]
        manager=(root/"main.py").read_text(encoding="utf-8")
        self.assertIn('QGroupBox("회원 검색 및 목록")',manager)
        self.assertIn('QGroupBox("선택 회원 작업',manager)
        self.assertIn('QGroupBox("뽑기권 관리")',manager)
        self.assertIn('self.member_search.returnPressed.connect(self.load_members)',manager)
        self.assertIn('self._permission_controls["뽑기권 무상 지급"]=("members_edit",grant_tickets_button)',manager)
        self.assertIn('self.members_table.setSelectionMode(QAbstractItemView.ExtendedSelection)',manager)

    def test_member_actions_keep_server_capability_gating(self):
        root=Path(__file__).resolve().parents[1]
        manager=(root/"main.py").read_text(encoding="utf-8")
        self.assertIn('("회원 삭제","members_delete",delete_button)',manager)
        self.assertIn('("회원 구매 내역","orders_read",orders_button)',manager)
        self.assertIn('("선택 회원 일괄 차단","members_ban",batch_ban)',manager)


class ManagerSalesWorkflowLayoutTests(unittest.TestCase):
    def test_product_actions_are_grouped_and_easy_to_scan(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        self.assertIn('tools=QGridLayout(); tools.setHorizontalSpacing(8)',manager)
        self.assertIn('catalog_tools=QGridLayout()',manager)
        for handler in ("self.new_product","self.edit_product","self.duplicate_product",
                        "self.archive_product","self.activate_product","self.show_product_history",
                        "self.import_product_catalog_csv","self.export_product_catalog_csv",
                        "self.export_product_profitability_csv","self.export_inventory_alerts"):
            self.assertIn(handler,manager)
    def test_order_actions_use_compact_two_column_layout(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        self.assertIn('order_actions=QGridLayout()',manager)
        for handler in ("self.view_selected_order","self.track_selected_order",
                        "self.update_selected_order","self.export_orders_page_csv"):
            self.assertIn(handler,manager)
        self.assertIn('self.order_track_button=self.button("선택 주문 배송 조회",self.track_selected_order)',manager)

    def test_tracking_uses_the_actual_orders_table(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        method=manager.split("    def track_selected_order(self):",1)[1].split("\n    def ",1)[0]
        self.assertIn("row=self.order_table.currentRow()",method)
        self.assertNotIn("self.orders_table",method)
        self.assertIn('self.order_table=QTableWidget(0,7)',manager)


class ManagerDashboardShortcutTests(unittest.TestCase):
    def test_dashboard_has_permission_aware_workflow_shortcuts(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        for label in ("회원 관리 열기","상품 관리 열기","홈페이지 꾸미기 열기","주문 관리 열기"):
            self.assertIn(label,manager)
        self.assertIn('self.dashboard_orders_shortcut.setVisible(bool(caps.intersection({"orders_read","orders_manage"})))',manager)
        self.assertIn('self._permission_controls["대시보드 "+label]=(capability,button)',manager)
        self.assertIn('if not hasattr(self, "_permission_controls"): self._permission_controls = {}',manager)


class ManagerSettingsLayoutTests(unittest.TestCase):
    def test_settings_are_grouped_and_token_state_is_visible(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        self.assertIn('QGroupBox("홈페이지 데이터 연결 · Supabase")',manager)
        self.assertIn('QGroupBox("소스 코드 및 배포 관리 · GitHub")',manager)
        self.assertIn('self.github_token_status=QLabel(',manager)
        self.assertIn('if self.token.text().strip(): self.store.save_github_token(self.token.text().strip())',manager)
        self.assertIn('self.github_token_status.setText(',manager)
        self.assertIn('토큰 입력란을 비워두면 기존 토큰을 유지합니다.',manager)


class ManagerDataToolsLayoutTests(unittest.TestCase):
    def test_member_data_and_backup_actions_use_compact_grids(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        data_page=manager.split("    def data_page(self):",1)[1].split("\n    def ",1)[0]
        self.assertIn("tools=QGridLayout()",data_page)
        self.assertIn("backup_tools=QGridLayout()",data_page)
        self.assertIn("index//2,index%2",data_page)
        self.assertIn('self.button("선택 백업 무결성 검사",self.verify_selected_backup)',data_page)
        self.assertIn("server_export_tools=QGridLayout()",data_page)

class SelectedBackupValidationConsistencyTests(unittest.TestCase):
    def test_selected_backup_uses_shared_integrity_validator_and_rejects_symlinks(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        method=manager.split("    def verify_selected_backup(self):",1)[1].split("\n    def ",1)[0]
        self.assertIn("inspect_backup_integrity(backup)",method)
        self.assertIn("backup_path.is_symlink()",method)
        self.assertIn('if not result["valid"]:',method)
        self.assertIn('if result["verified"]:',method)

class RestoreBackupValidationConsistencyTests(unittest.TestCase):
    def test_restore_uses_same_integrity_validator_as_backup_inspection(self):
        root=Path(__file__).resolve().parents[2]
        manager=(root/"manager"/"main.py").read_text(encoding="utf-8")
        method=manager.split("    def restore_data(self):",1)[1].split("\n    def ",1)[0]
        self.assertIn("integrity=inspect_backup_integrity(backup)",method)
        self.assertIn('if not integrity["valid"]:',method)
        self.assertIn('legacy_backup=not integrity["verified"]',method)

