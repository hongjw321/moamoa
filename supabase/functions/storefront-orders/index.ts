// MOAMOA authenticated storefront order API.
// Customers may create orders and read only their own order history.
// Stock checks, price snapshots, idempotency and reservations are enforced in PostgreSQL.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Content-Type": "application/json",
};
const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: corsHeaders });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return reply({ error: "Method not allowed" }, 405);
  try {
    const authHeader = req.headers.get("Authorization") || "";
    if (!authHeader.startsWith("Bearer ")) return reply({ error: "로그인이 필요합니다." }, 401);
    const token = authHeader.slice("Bearer ".length);
    const supabaseUrl = Deno.env.get("SUPABASE_URL");
    const publishableKeys = JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") || "{}");
    const secretKeys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") || "{}");
    const anonKey = publishableKeys.default || Deno.env.get("SUPABASE_ANON_KEY");
    const serviceRoleKey = secretKeys.default || Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
    if (!supabaseUrl || !anonKey || !serviceRoleKey) {
      return reply({ error: "주문 서비스 서버 설정이 완료되지 않았습니다." }, 503);
    }
    const userClient = createClient(supabaseUrl, anonKey, {
      global: { headers: { Authorization: `Bearer ${token}` } },
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const { data: { user }, error: authError } = await userClient.auth.getUser(token);
    if (authError || !user?.id || !user.email) return reply({ error: "로그인이 만료되었습니다." }, 401);
    const admin = createClient(supabaseUrl, serviceRoleKey, {
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const body = await req.json();
    const action = String(body.action || "");
    if (action === "get_my_tier_summary") {
      const { data, error } = await admin.rpc("moamoa_member_tier_summary", { p_user_id: user.id });
      if (error) {
        console.error("Member tier summary failed:", error.message);
        return reply({ error: "회원 등급 정보를 불러오지 못했습니다." }, 500);
      }
      return reply(data || { tier: "일반", total_spend_krw: 0, paid_order_count: 0 });
    }
    if (action === "validate_coupon") {
      const code = String(body.code || "").trim().toUpperCase();
      const subtotal = Number(body.subtotal_amount_krw);
      if (!/^[A-Z0-9][A-Z0-9_-]{2,39}$/.test(code) ||
          !Number.isSafeInteger(subtotal) || subtotal < 1 || subtotal > 100000000) {
        return reply({ error: "쿠폰 코드 또는 상품 금액을 확인해 주세요." }, 400);
      }
      const { data, error } = await admin.rpc("preview_moamoa_coupon", {
        p_code: code, p_user_id: user.id, p_subtotal: subtotal,
      });
      if (error) {
        const expected = new Set(["P0001", "22023", "28000"]);
        return reply({ error: expected.has(error.code) ? error.message : "쿠폰을 확인하지 못했습니다." },
          expected.has(error.code) ? 409 : 500);
      }
      return reply(data || { valid: false });
    }
    if (action === "get_payment_config") {
      const clientKey = Deno.env.get("TOSS_CLIENT_KEY") || "";
      // Keep this rollout test-only. A live key is deliberately rejected here.
      if (!clientKey.startsWith("test_")) {
        return reply({ configured: false, error: "테스트용 토스페이먼츠 클라이언트 키가 아직 설정되지 않았습니다." }, 503);
      }
      return reply({ configured: true, client_key: clientKey, mode: "test" });
    }
    if (action === "confirm_payment") {
      const paymentKey = String(body.paymentKey || "").trim();
      const orderId = String(body.orderId || "").trim();
      const amount = Number(body.amount);
      if (!paymentKey || paymentKey.length > 200 || !orderId || orderId.length > 80 ||
          !Number.isSafeInteger(amount) || amount <= 0) {
        return reply({ error: "결제 승인 정보가 올바르지 않습니다." }, 400);
      }
      const { data: order, error: orderError } = await admin.from("moamoa_orders")
        .select("id,order_number,user_id,status,payment_status,total_amount_krw,reservation_expires_at,payment_transaction_id")
        .eq("order_number", orderId).eq("user_id", user.id).maybeSingle();
      if (orderError) throw orderError;
      if (!order) return reply({ error: "회원님의 주문을 찾을 수 없습니다." }, 404);
      if (order.status === "paid" && order.payment_status === "paid" &&
          order.payment_transaction_id === paymentKey) {
        return reply({ confirmed: true, already_confirmed: true, order_number: order.order_number });
      }
      if (order.status !== "pending_payment" ||
          !["unverified", "pending", "processing"].includes(order.payment_status)) {
        return reply({ error: "결제 가능한 주문 상태가 아닙니다." }, 409);
      }
      if (Number(order.total_amount_krw) !== amount) {
        return reply({ error: "주문 금액이 서버에 저장된 금액과 일치하지 않습니다." }, 409);
      }
      if (order.payment_status !== "processing" &&
          (!order.reservation_expires_at || Date.parse(order.reservation_expires_at) <= Date.now())) {
        return reply({ error: "재고 예약 시간이 만료되었습니다. 주문을 다시 진행해 주세요." }, 409);
      }
      if (order.payment_status === "processing" && order.payment_transaction_id !== paymentKey) {
        return reply({ error: "다른 결제 요청의 승인 여부를 확인 중입니다. 잠시 후 다시 확인해 주세요." }, 409);
      }
      const secretKey = Deno.env.get("TOSS_SECRET_KEY") || "";
      if (!secretKey.startsWith("test_")) {
        return reply({ error: "테스트용 토스페이먼츠 시크릿 키가 서버에 설정되지 않았습니다." }, 503);
      }
      // Atomically claim the reservation before calling the PG. The expiry job
      // and customer/admin cancellation must not release stock during confirmation.
      if (order.payment_status !== "processing") {
        const { data: claimed, error: claimError } = await admin.from("moamoa_orders")
          .update({ payment_status: "processing", payment_transaction_id: paymentKey, updated_at: new Date().toISOString() })
          .eq("id", order.id).eq("status", "pending_payment")
          .in("payment_status", ["unverified", "pending"])
          .gt("reservation_expires_at", new Date().toISOString())
          .select("id").maybeSingle();
        if (claimError) throw claimError;
        if (!claimed) {
          const { data: latest } = await admin.from("moamoa_orders")
            .select("status,payment_status,payment_transaction_id")
            .eq("id", order.id).maybeSingle();
          if (latest?.status === "paid" && latest?.payment_status === "paid" &&
              latest?.payment_transaction_id === paymentKey) {
            return reply({ confirmed: true, already_confirmed: true, order_number: order.order_number });
          }
          if (latest?.status !== "pending_payment" || latest?.payment_status !== "processing" ||
              latest?.payment_transaction_id !== paymentKey) {
            return reply({ error: "주문 예약이 만료되었거나 상태가 변경되었습니다. 주문 내역을 확인해 주세요." }, 409);
          }
        }
      }
      const auth = "Basic " + btoa(secretKey + ":");
      const tossResponse = await fetch("https://api.tosspayments.com/v1/payments/confirm", {
        method: "POST",
        headers: { "Authorization": auth, "Content-Type": "application/json" },
        body: JSON.stringify({ paymentKey, orderId, amount }),
        signal: AbortSignal.timeout(15000),
      });
      let tossResult = await tossResponse.json().catch(() => ({}));
      if (!tossResponse.ok) {
        // A retry may reach Toss after the first confirmation succeeded but the
        // response was lost. Reconcile by paymentKey before deciding anything.
        const lookup = await fetch("https://api.tosspayments.com/v1/payments/" + encodeURIComponent(paymentKey), {
          method: "GET", headers: { "Authorization": auth }, signal: AbortSignal.timeout(10000),
        });
        const lookupResult = await lookup.json().catch(() => ({}));
        if (!lookup.ok) {
          console.error("MOAMOA Toss test confirmation unresolved:", tossResponse.status, tossResult.code || "unknown");
          // Keep payment_status=processing so expiry/cancel cannot release stock
          // while the PG outcome is unknown. Retry the same paymentKey to reconcile.
          return reply({ error: "결제 승인 여부를 확인 중입니다. 새 주문을 만들지 말고 잠시 후 같은 주문을 다시 확인해 주세요." }, 503);
        }
        if (lookupResult.status !== "DONE" || lookupResult.orderId !== orderId ||
            Number(lookupResult.totalAmount) !== amount || lookupResult.paymentKey !== paymentKey) {
          const { error: releaseError } = await admin.from("moamoa_orders")
            .update({ payment_status: "unverified", payment_transaction_id: "", updated_at: new Date().toISOString() })
            .eq("id", order.id).eq("status", "pending_payment")
            .eq("payment_status", "processing").eq("payment_transaction_id", paymentKey);
          if (releaseError) throw releaseError;
          return reply({ error: "토스페이먼츠 결제가 승인되지 않았습니다. 주문 내역에서 상태를 확인해 주세요." }, 409);
        }
        tossResult = lookupResult;
      }
      if (tossResult.status !== "DONE" || tossResult.orderId !== orderId ||
          Number(tossResult.totalAmount) !== amount || tossResult.paymentKey !== paymentKey) {
        // Do not release stock on a mismatched PG response; it needs reconciliation.
        return reply({ error: "PG 승인 결과와 주문 정보가 일치하지 않습니다. 주문 내역을 확인해 주세요." }, 409);
      }
      const { data: changed, error: updateError } = await admin.from("moamoa_orders")
        .update({
          status: "paid", payment_status: "paid", payment_provider: "tosspayments",
          payment_transaction_id: paymentKey, updated_at: new Date().toISOString(),
        })
        .eq("id", order.id).eq("status", "pending_payment")
        .eq("payment_status", "processing").eq("payment_transaction_id", paymentKey).select("id").maybeSingle();
      if (updateError) throw updateError;
      if (!changed) {
        const { data: latest } = await admin.from("moamoa_orders")
          .select("status,payment_status,payment_transaction_id")
          .eq("id", order.id).maybeSingle();
        if (latest?.status === "paid" && latest?.payment_status === "paid" &&
            latest?.payment_transaction_id === paymentKey) {
          return reply({ confirmed: true, already_confirmed: true, order_number: order.order_number });
        }
        // Leave the order in processing when PG said DONE but the DB update
        // did not complete. This prevents an unpaid-expiry job from releasing
        // inventory for a potentially paid order.
        return reply({ error: "결제는 승인됐지만 주문 반영이 지연되고 있습니다. 새 주문을 만들지 말고 고객센터에 문의해 주세요." }, 503);
      }
      return reply({ confirmed: true, order_number: order.order_number, amount });
    }
    if (action === "create_order") {
      const idempotencyKey = String(body.idempotency_key || "");
      if (!/^[A-Za-z0-9-]{16,120}$/.test(idempotencyKey)) {
        return reply({ error: "주문 요청 정보가 올바르지 않습니다. 다시 시도해 주세요." }, 400);
      }
      const customer = body.customer && typeof body.customer === "object" ? body.customer : {};
      const items = Array.isArray(body.items) ? body.items : [];
      const { data, error } = await admin.rpc("create_moamoa_order", {
        p_idempotency_key: idempotencyKey,
        p_customer: {
          name: String(customer.name || "").trim(),
          email: String(customer.email || user.email).trim().toLowerCase(),
          phone: String(customer.phone || "").trim(),
          postcode: String(customer.postcode || "").trim(),
          address: String(customer.address || "").trim(),
          address_detail: String(customer.address_detail || "").trim(),
          note: String(customer.note || "").trim(),
        },
        p_items: items.map((item: any) => ({
          product_id: String(item?.product_id || ""),
          quantity: Number(item?.quantity),
          options: Array.isArray(item?.options) ? item.options.slice(0, 8).map((option: any) => ({
            group_name: String(option?.group_name || "").slice(0, 30),
            choice_name: String(option?.choice_name || "").slice(0, 40),
          })) : [],
        })),
        p_user_id: user.id,
        p_coupon_code: String(body.coupon_code || "").trim().toUpperCase() || null,
      });
      if (error) {
        console.error("MOAMOA create order failed:", error.code, error.message);
        const expected = new Set(["P0001", "22023", "28000"]);
        return reply({ error: expected.has(error.code) ? error.message : "주문을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요." },
          expected.has(error.code) ? 409 : 500);
      }
      return reply(data || { success: false }, 200);
    }
    if (action === "cancel_my_order") {
      const orderId = String(body.order_id || "");
      if (!/^[0-9a-f-]{36}$/i.test(orderId)) return reply({ error: "주문 번호가 올바르지 않습니다." }, 400);
      const { data, error } = await admin.rpc("cancel_moamoa_order", {
        p_order_id: orderId, p_user_id: user.id,
      });
      if (error) {
        const expected = new Set(["P0001", "P0002", "42501"]);
        return reply({ error: expected.has(error.code) ? error.message : "주문을 취소하지 못했습니다." },
          expected.has(error.code) ? 409 : 500);
      }
      return reply(data || { cancelled: false });
    }
    if (action === "list_my_orders") {
      const { data, error } = await admin.from("moamoa_orders")
        .select("id,order_number,items,subtotal_amount_krw,discount_amount_krw,coupon_code,total_amount_krw,status,payment_status,tracking_company,tracking_number,created_at,reservation_expires_at")
        .eq("user_id", user.id).order("created_at", { ascending: false }).limit(100);
      if (error) throw error;
      return reply({ orders: data || [] });
    }
    return reply({ error: "지원하지 않는 요청입니다." }, 400);
  } catch (error) {
    console.error("MOAMOA storefront order API error:", error);
    return reply({ error: "주문 서비스 처리 중 문제가 발생했습니다." }, 500);
  }
});
