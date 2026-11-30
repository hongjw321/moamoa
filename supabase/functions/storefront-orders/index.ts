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
        })),
        p_user_id: user.id,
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
        .select("id,order_number,items,total_amount_krw,status,payment_status,tracking_company,tracking_number,created_at,reservation_expires_at")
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
