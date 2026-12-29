// MOAMOA paid gacha ticket checkout. All prices and ticket quantities are read from admin-managed settings.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Content-Type": "application/json",
};
const reply = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: corsHeaders });

const DEFAULT_PACKAGES = [
  { id: "ticket_1", name: "뽑기권 1장", tickets: 1, price_krw: 1000, active: true },
  { id: "ticket_5", name: "뽑기권 5장", tickets: 5, price_krw: 4500, active: true },
  { id: "ticket_10", name: "뽑기권 10장", tickets: 10, price_krw: 8000, active: true },
];

function readPackages(settings: any) {
  if (settings?.gacha_ticket_packages === undefined) return DEFAULT_PACKAGES;
  if (!Array.isArray(settings.gacha_ticket_packages)) return [];
  const source = settings.gacha_ticket_packages;
  const expected = [
    { id: "ticket_1", tickets: 1 },
    { id: "ticket_5", tickets: 5 },
    { id: "ticket_10", tickets: 10 },
  ];
  // Fail closed per package: malformed or duplicated settings must never
  // change the number of tickets sold under another package identifier.
  return expected.flatMap((spec) => {
    const matches = source.filter((item: any) => item && item.id === spec.id);
    if (matches.length !== 1) return [];
    const item = matches[0];
    const price = Number(item.price_krw);
    if (Number(item.tickets) !== spec.tickets ||
        !Number.isSafeInteger(price) || price < 100 || price > 1000000 ||
        typeof item.active !== "boolean" || item.active !== true) return [];
    const name = typeof item.name === "string" ? item.name.trim() : "";
    return [{
      id: spec.id,
      name: (name || `뽑기권 ${spec.tickets}장`).slice(0, 40),
      tickets: spec.tickets,
      price_krw: price,
      active: true,
    }];
  });
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return reply({ error: "Method not allowed" }, 405);
  try {
    const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
    const publishableKeys = JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") || "{}");
    const secretKeys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") || "{}");
    const anonKey = publishableKeys.default || Deno.env.get("SUPABASE_ANON_KEY") || "";
    const serviceRoleKey = secretKeys.default || Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
    if (!supabaseUrl || !anonKey || !serviceRoleKey) {
      return reply({ error: "뽑기권 결제 서비스 서버 설정이 완료되지 않았습니다." }, 503);
    }
    const admin = createClient(supabaseUrl, serviceRoleKey, {
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const body = await req.json().catch(() => ({}));
    const action = String(body.action || "");

    const { data: settingsRow, error: settingsError } = await admin.from("moamoa_site_settings")
      .select("settings").eq("setting_key", "homepage").maybeSingle();
    if (settingsError) throw settingsError;
    const packages = readPackages(settingsRow?.settings);

    // Ticket prices are public; this action deliberately does not require a member session.
    if (action === "get_packages") return reply({ packages });

    const authHeader = req.headers.get("Authorization") || "";
    if (!authHeader.startsWith("Bearer ")) return reply({ error: "로그인이 필요합니다." }, 401);
    const token = authHeader.slice("Bearer ".length);
    const userClient = createClient(supabaseUrl, anonKey, {
      global: { headers: { Authorization: `Bearer ${token}` } },
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const { data: { user }, error: authError } = await userClient.auth.getUser(token);
    if (authError || !user?.id || !user.email) return reply({ error: "로그인이 만료되었습니다." }, 401);

    if (action === "get_history") {
      const limit = Math.max(1, Math.min(50, Number(body.limit) || 20));
      const { data, error } = await admin.from("moamoa_gacha_ticket_ledger")
        .select("id,delta,transaction_type,reference_id,metadata,created_at")
        .eq("user_id", user.id).order("created_at", { ascending: false }).limit(limit);
      if (error) throw error;
      return reply({ entries: data || [] });
    }

    if (action === "get_balance") {
      const { data, error } = await admin.rpc("get_my_gacha_ticket_balance", { p_user_id: user.id });
      if (error) throw error;
      return reply({ balance: Number(data || 0) });
    }

    if (action === "draw_characters") {
      const drawCount = Number(body.draw_count);
      const animal = body.animal == null || body.animal === "전체" ? null : String(body.animal);
      const requestId = String(body.request_id || "");
      if (![1, 10].includes(drawCount) || !/^[0-9a-f-]{36}$/i.test(requestId) ||
          (animal !== null && (animal.length < 1 || animal.length > 40))) {
        return reply({ error: "뽑기 요청 정보가 올바르지 않습니다." }, 400);
      }
      const { data, error } = await admin.rpc("draw_paid_characters", {
        p_user_id: user.id,
        p_animal: animal,
        p_draw_count: drawCount,
        p_request_id: requestId,
      });
      if (error) {
        const expected = new Set(["P0001", "22023", "28000", "55000"]);
        return reply({ error: expected.has(error.code) ? error.message : "뽑기를 처리하지 못했습니다." },
          expected.has(error.code) ? 409 : 500);
      }
      return reply(data || { ok: false });
    }

    if (action === "get_payment_config") {
      const clientKey = Deno.env.get("TOSS_CLIENT_KEY") || "";
      const secretKey = Deno.env.get("TOSS_SECRET_KEY") || "";
      if (!clientKey.startsWith("test_") || !secretKey.startsWith("test_")) {
        return reply({ configured: false, error: "토스페이먼츠 테스트용 클라이언트·시크릿 키 설정을 확인해 주세요." }, 503);
      }
      return reply({ configured: true, client_key: clientKey, mode: "test" });
    }

    if (action === "create_order") {
      const packageId = String(body.package_id || "");
      const idempotencyKey = String(body.idempotency_key || "");
      if (!/^[A-Za-z0-9-]{16,80}$/.test(idempotencyKey)) {
        return reply({ error: "주문 요청 정보가 올바르지 않습니다. 다시 시도해 주세요." }, 400);
      }
      const selected = packages.find((item: any) => item.id === packageId);
      if (!selected) return reply({ error: "현재 판매 중인 뽑기권 상품이 아닙니다." }, 409);

      const { data: existing, error: existingError } = await admin.from("moamoa_gacha_ticket_orders")
        .select("id,order_number,package_id,package_name,ticket_count,total_amount_krw,status,payment_status,reservation_expires_at")
        .eq("user_id", user.id).eq("idempotency_key", idempotencyKey).maybeSingle();
      if (existingError) throw existingError;
      if (existing) {
        // An idempotency key is bound to its original package. Reusing it for
        // another package must not silently return a differently priced order.
        if (existing.package_id !== selected.id ||
            Number(existing.ticket_count) !== selected.tickets ||
            Number(existing.total_amount_krw) !== selected.price_krw) {
          return reply({ error: "이미 다른 상품에 연결된 주문 요청입니다. 다시 시도해 주세요." }, 409);
        }
        return reply({ order: existing });
      }

      const orderNumber = "MOAT-" + crypto.randomUUID();
      const expiresAt = new Date(Date.now() + 15 * 60 * 1000).toISOString();
      const { data: order, error: insertError } = await admin.from("moamoa_gacha_ticket_orders")
        .insert({
          order_number: orderNumber,
          user_id: user.id,
          package_id: selected.id,
          package_name: selected.name,
          ticket_count: selected.tickets,
          total_amount_krw: selected.price_krw,
          idempotency_key: idempotencyKey,
          status: "pending_payment",
          payment_status: "unverified",
          reservation_expires_at: expiresAt,
        })
        .select("id,order_number,package_name,ticket_count,total_amount_krw,status,payment_status,reservation_expires_at")
        .single();
      if (insertError?.code === "23505") {
        // Concurrent retries can race between the initial lookup and insert.
        // Resolve the unique-key winner and return it only for the same package.
        const { data: raced, error: racedError } = await admin.from("moamoa_gacha_ticket_orders")
          .select("id,order_number,package_id,package_name,ticket_count,total_amount_krw,status,payment_status,reservation_expires_at")
          .eq("user_id", user.id).eq("idempotency_key", idempotencyKey).maybeSingle();
        if (racedError) throw racedError;
        if (raced && raced.package_id === selected.id &&
            Number(raced.ticket_count) === selected.tickets &&
            Number(raced.total_amount_krw) === selected.price_krw) {
          return reply({ order: raced });
        }
        if (raced) return reply({ error: "이미 다른 상품에 연결된 주문 요청입니다. 다시 시도해 주세요." }, 409);
      }
      if (insertError) throw insertError;
      return reply({ order });
    }

    if (action === "confirm_payment") {
      const paymentKey = String(body.paymentKey || "").trim();
      const orderId = String(body.orderId || "").trim();
      const amount = Number(body.amount);
      if (!paymentKey || paymentKey.length > 200 || !/^MOAT-[0-9a-f-]{36}$/i.test(orderId) ||
          !Number.isSafeInteger(amount) || amount < 100) {
        return reply({ error: "결제 승인 정보가 올바르지 않습니다." }, 400);
      }
      const { data: order, error: orderError } = await admin.from("moamoa_gacha_ticket_orders")
        .select("id,order_number,user_id,status,payment_status,total_amount_krw,reservation_expires_at,payment_transaction_id,ticket_count")
        .eq("order_number", orderId).eq("user_id", user.id).maybeSingle();
      if (orderError) throw orderError;
      if (!order) return reply({ error: "회원님의 뽑기권 주문을 찾을 수 없습니다." }, 404);
      if (order.status === "paid" && order.payment_status === "paid" &&
          order.payment_transaction_id === paymentKey) {
        const { data: credited, error: creditError } = await admin.rpc("credit_gacha_tickets", { p_order_id: order.id });
        if (creditError) throw creditError;
        return reply({ confirmed: true, already_confirmed: true, order_number: order.order_number,
          ticket_count: order.ticket_count, remaining_tickets: Number(credited?.remaining_tickets || 0) });
      }
      if (order.status !== "pending_payment" || !["unverified", "processing"].includes(order.payment_status)) {
        return reply({ error: "결제 가능한 주문 상태가 아닙니다." }, 409);
      }
      if (Number(order.total_amount_krw) !== amount) {
        return reply({ error: "결제 금액이 서버 주문 금액과 일치하지 않습니다." }, 409);
      }
      if (order.payment_status !== "processing" &&
          (!order.reservation_expires_at || Date.parse(order.reservation_expires_at) <= Date.now())) {
        return reply({ error: "결제 대기 시간이 만료되었습니다. 상품을 다시 선택해 주세요." }, 409);
      }
      if (order.payment_status === "processing" && order.payment_transaction_id !== paymentKey) {
        return reply({ error: "다른 결제 요청의 승인 여부를 확인 중입니다." }, 409);
      }
      const secretKey = Deno.env.get("TOSS_SECRET_KEY") || "";
      if (!secretKey.startsWith("test_")) {
        return reply({ error: "토스페이먼츠 테스트용 시크릿 키가 서버에 설정되지 않았습니다." }, 503);
      }
      if (order.payment_status !== "processing") {
        const { data: claimed, error: claimError } = await admin.from("moamoa_gacha_ticket_orders")
          .update({ payment_status: "processing", payment_transaction_id: paymentKey, updated_at: new Date().toISOString() })
          .eq("id", order.id).eq("status", "pending_payment").eq("payment_status", "unverified")
          .gt("reservation_expires_at", new Date().toISOString())
          .select("id").maybeSingle();
        if (claimError) throw claimError;
        if (!claimed) return reply({ error: "주문 상태가 변경되었습니다. 주문을 다시 확인해 주세요." }, 409);
      }

      const authorization = "Basic " + btoa(secretKey + ":");
      const confirmResponse = await fetch("https://api.tosspayments.com/v1/payments/confirm", {
        method: "POST",
        headers: { Authorization: authorization, "Content-Type": "application/json" },
        body: JSON.stringify({ paymentKey, orderId, amount }),
        signal: AbortSignal.timeout(15000),
      });
      let payment = await confirmResponse.json().catch(() => ({}));
      if (!confirmResponse.ok) {
        const lookup = await fetch("https://api.tosspayments.com/v1/payments/" + encodeURIComponent(paymentKey), {
          method: "GET", headers: { Authorization: authorization }, signal: AbortSignal.timeout(10000),
        });
        const lookupPayment = await lookup.json().catch(() => ({}));
        if (!lookup.ok) return reply({ error: "결제 승인 여부를 확인 중입니다. 같은 결제 요청으로 잠시 후 다시 확인해 주세요." }, 503);
        if (lookupPayment.status !== "DONE") {
          await admin.from("moamoa_gacha_ticket_orders")
            .update({ payment_status: "failed", payment_transaction_id: "", updated_at: new Date().toISOString() })
            .eq("id", order.id).eq("payment_status", "processing").eq("payment_transaction_id", paymentKey);
          return reply({ error: "결제가 완료되지 않았습니다. 뽑기권 상품을 다시 선택해 주세요." }, 409);
        }
        payment = lookupPayment;
      }
      if (payment.status !== "DONE" || payment.orderId !== orderId ||
          Number(payment.totalAmount) !== amount || payment.paymentKey !== paymentKey) {
        return reply({ error: "토스페이먼츠 승인 정보와 주문 정보가 일치하지 않습니다." }, 409);
      }

      const { data: changed, error: updateError } = await admin.from("moamoa_gacha_ticket_orders")
        .update({
          status: "paid", payment_status: "paid", payment_provider: "tosspayments",
          payment_transaction_id: paymentKey, updated_at: new Date().toISOString(),
        })
        .eq("id", order.id).eq("status", "pending_payment").eq("payment_status", "processing")
        .eq("payment_transaction_id", paymentKey).select("id").maybeSingle();
      if (updateError) throw updateError;
      if (!changed) {
        const { data: latest, error: latestError } = await admin.from("moamoa_gacha_ticket_orders")
          .select("status,payment_status,payment_transaction_id").eq("id", order.id).maybeSingle();
        if (latestError) throw latestError;
        if (latest?.status !== "paid" || latest?.payment_status !== "paid" || latest?.payment_transaction_id !== paymentKey) {
          return reply({ error: "결제는 승인됐지만 충전 반영을 확인 중입니다. 새 주문을 만들지 말고 다시 확인해 주세요." }, 503);
        }
      }
      const { data: credited, error: creditError } = await admin.rpc("credit_gacha_tickets", { p_order_id: order.id });
      if (creditError) {
        console.error("MOAMOA paid gacha ticket credit failed:", creditError.message);
        return reply({ error: "결제는 승인됐지만 뽑기권 지급이 지연되고 있습니다. 주문번호를 보관하고 고객센터에 문의해 주세요." }, 503);
      }
      return reply({ confirmed: true, order_number: order.order_number,
        ticket_count: order.ticket_count, remaining_tickets: Number(credited?.remaining_tickets || 0) });
    }

    return reply({ error: "지원하지 않는 요청입니다." }, 400);
  } catch (error) {
    console.error("MOAMOA gacha ticket checkout failed:", error);
    return reply({ error: "뽑기권 결제 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요." }, 500);
  }
});
