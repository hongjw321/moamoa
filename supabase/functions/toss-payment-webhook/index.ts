// MOAMOA Toss Payments webhook receiver.
// JWT is disabled for this endpoint; every request is authenticated by Toss HMAC.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function parseTransmissionTime(value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (/^\d{10,13}$/.test(trimmed)) {
    const numeric = Number(trimmed);
    return trimmed.length <= 10 ? numeric * 1000 : numeric;
  }
  const parsed = Date.parse(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

async function verifyTossSignature(rawBody: string, transmissionTime: string, header: string, secret: string) {
  const timestamp = parseTransmissionTime(transmissionTime);
  if (timestamp === null || Math.abs(Date.now() - timestamp) > 5 * 60 * 1000) return false;
  if (!header || !secret || secret.length !== 64) return false;

  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["verify"],
  );
  const signedPayload = new TextEncoder().encode(rawBody + ":" + transmissionTime);
  const candidates = header.split(",").map((part) => part.trim()).filter(Boolean);
  for (const candidate of candidates) {
    const match = /^v1:([A-Za-z0-9+/]+={0,2})$/.exec(candidate);
    if (!match) continue;
    try {
      const signature = Uint8Array.from(atob(match[1]), (char) => char.charCodeAt(0));
      if (await crypto.subtle.verify("HMAC", key, signature, signedPayload)) return true;
    } catch {
      // Ignore malformed/old signatures and continue with any rotated-key signature.
    }
  }
  return false;
}

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return json({ error: "Method not allowed" }, 405);

  try {
    const rawBody = await req.text();
    if (rawBody.length > 64 * 1024) return json({ error: "Payload too large" }, 413);

    const transmissionTime = req.headers.get("tosspayments-webhook-transmission-time") || "";
    const signature = req.headers.get("tosspayments-webhook-signature") || "";
    const webhookSecret = Deno.env.get("TOSS_WEBHOOK_SECURITY_KEY") || "";
    if (!(await verifyTossSignature(rawBody, transmissionTime, signature, webhookSecret))) {
      return json({ error: "Invalid webhook signature or stale transmission" }, 401);
    }

    let event: any;
    try {
      event = JSON.parse(rawBody);
    } catch {
      return json({ error: "Invalid JSON payload" }, 400);
    }
    if (event?.eventType !== "PAYMENT_STATUS_CHANGED") {
      return json({ received: true, ignored: true });
    }

    const paymentKey = String(event?.data?.paymentKey || "");
    if (!paymentKey || paymentKey.length > 200) return json({ error: "Missing payment key" }, 400);

    const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
    const secretKeys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") || "{}");
    const serviceRoleKey = secretKeys.default || Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
    const tossSecretKey = Deno.env.get("TOSS_SECRET_KEY") || "";
    if (!supabaseUrl || !serviceRoleKey || !tossSecretKey) {
      console.error("MOAMOA Toss webhook server secrets are incomplete");
      return json({ error: "Webhook server configuration is incomplete" }, 503);
    }

    // Never trust the webhook body as the payment source of truth.
    const auth = "Basic " + btoa(tossSecretKey + ":");
    const paymentResponse = await fetch(
      "https://api.tosspayments.com/v1/payments/" + encodeURIComponent(paymentKey),
      { method: "GET", headers: { Authorization: auth }, signal: AbortSignal.timeout(10000) },
    );
    const payment = await paymentResponse.json().catch(() => ({}));
    if (!paymentResponse.ok) {
      console.error("MOAMOA Toss payment lookup failed:", paymentResponse.status, payment.code || "unknown");
      return json({ error: "Payment lookup failed" }, 503);
    }

    if (payment.status !== "DONE") return json({ received: true, ignored: true, status: payment.status });
    const orderNumber = String(payment.orderId || "");
    const amount = Number(payment.totalAmount);
    if (!orderNumber || !Number.isSafeInteger(amount) || amount <= 0 || payment.paymentKey !== paymentKey) {
      return json({ error: "Invalid payment details" }, 400);
    }

    const admin = createClient(supabaseUrl, serviceRoleKey, {
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const { data: order, error: orderError } = await admin.from("moamoa_orders")
      .select("id,order_number,status,payment_status,total_amount_krw,payment_transaction_id,reservation_expires_at")
      .eq("order_number", orderNumber).maybeSingle();
    if (orderError) throw orderError;
    if (!order) {
      const { data: ticketOrder, error: ticketOrderError } = await admin.from("moamoa_gacha_ticket_orders")
        .select("id,order_number,status,payment_status,total_amount_krw,payment_transaction_id,reservation_expires_at")
        .eq("order_number", orderNumber).maybeSingle();
      if (ticketOrderError) throw ticketOrderError;
      if (!ticketOrder) return json({ error: "Order not found" }, 404);
      if (Number(ticketOrder.total_amount_krw) !== amount || payment.orderId !== ticketOrder.order_number) {
        return json({ error: "Ticket payment does not match order" }, 409);
      }
      if (ticketOrder.status === "paid" && ticketOrder.payment_status === "paid" &&
          ticketOrder.payment_transaction_id === paymentKey) {
        const { error: creditError } = await admin.rpc("credit_gacha_tickets", { p_order_id: ticketOrder.id });
        if (creditError) throw creditError;
        return json({ received: true, already_confirmed: true, order_number: orderNumber });
      }
      if (ticketOrder.status !== "pending_payment" ||
          !["unverified", "processing"].includes(ticketOrder.payment_status)) {
        return json({ error: "Ticket order is not payable" }, 409);
      }
      if (ticketOrder.payment_status === "processing" && ticketOrder.payment_transaction_id !== paymentKey) {
        return json({ error: "Another ticket payment is being reconciled" }, 409);
      }
      if (ticketOrder.payment_status !== "processing" &&
          (!ticketOrder.reservation_expires_at || Date.parse(ticketOrder.reservation_expires_at) <= Date.now())) {
        return json({ error: "Ticket order reservation expired" }, 409);
      }
      const { data: ticketChanged, error: ticketUpdateError } = await admin.from("moamoa_gacha_ticket_orders")
        .update({
          status: "paid", payment_status: "paid", payment_provider: "tosspayments",
          payment_transaction_id: paymentKey, updated_at: new Date().toISOString(),
        })
        .eq("id", ticketOrder.id).eq("status", "pending_payment")
        .in("payment_status", ["unverified", "processing"])
        .select("id").maybeSingle();
      if (ticketUpdateError) throw ticketUpdateError;
      if (!ticketChanged) {
        const { data: latestTicket, error: latestTicketError } = await admin.from("moamoa_gacha_ticket_orders")
          .select("status,payment_status,payment_transaction_id").eq("id", ticketOrder.id).maybeSingle();
        if (latestTicketError) throw latestTicketError;
        if (latestTicket?.status !== "paid" || latestTicket?.payment_status !== "paid" ||
            latestTicket?.payment_transaction_id !== paymentKey) return json({ error: "Ticket payment state changed" }, 409);
      }
      const { error: ticketCreditError } = await admin.rpc("credit_gacha_tickets", { p_order_id: ticketOrder.id });
      if (ticketCreditError) throw ticketCreditError;
      return json({ received: true, confirmed: true, ticket_order: true, order_number: orderNumber, amount });
    }

    if (order.status === "paid" && order.payment_status === "paid" &&
        order.payment_transaction_id === paymentKey) {
      return json({ received: true, already_confirmed: true, order_number: orderNumber });
    }
    if (order.status !== "pending_payment" ||
        !["unverified", "pending", "processing"].includes(order.payment_status)) {
      console.error("MOAMOA paid Toss payment has no payable order:", orderNumber, order.status, order.payment_status);
      return json({ error: "Order is not payable; manual reconciliation required" }, 409);
    }
    if (Number(order.total_amount_krw) !== amount || payment.orderId !== orderNumber) {
      console.error("MOAMOA Toss amount/order mismatch:", orderNumber);
      return json({ error: "Payment does not match order" }, 409);
    }
    if (order.payment_status === "processing" && order.payment_transaction_id !== paymentKey) {
      return json({ error: "Another payment is being reconciled" }, 409);
    }
    if (order.payment_status !== "processing" &&
        (!order.reservation_expires_at || Date.parse(order.reservation_expires_at) <= Date.now())) {
      console.error("MOAMOA paid Toss payment arrived after reservation expiry:", orderNumber);
      return json({ error: "Order reservation expired; manual reconciliation required" }, 409);
    }

    const { data: changed, error: updateError } = await admin.from("moamoa_orders")
      .update({
        status: "paid",
        payment_status: "paid",
        payment_provider: "tosspayments",
        payment_transaction_id: paymentKey,
        updated_at: new Date().toISOString(),
      })
      .eq("id", order.id)
      .eq("status", "pending_payment")
      .in("payment_status", ["unverified", "pending", "processing"])
      .select("id").maybeSingle();
    if (updateError) throw updateError;
    if (!changed) {
      const { data: latest, error: latestError } = await admin.from("moamoa_orders")
        .select("status,payment_status,payment_transaction_id").eq("id", order.id).maybeSingle();
      if (latestError) throw latestError;
      if (latest?.status === "paid" && latest?.payment_status === "paid" &&
          latest?.payment_transaction_id === paymentKey) {
        return json({ received: true, already_confirmed: true, order_number: orderNumber });
      }
      return json({ error: "Order state changed; manual reconciliation required" }, 409);
    }

    // Existing database triggers finalize coupon redemption and enqueue fulfillment.
    return json({ received: true, confirmed: true, order_number: orderNumber, amount });
  } catch (error) {
    console.error("MOAMOA Toss webhook processing failed:", error);
    return json({ error: "Webhook processing failed" }, 500);
  }
});
