// MOAMOA administrator API.
// Required custom Edge Function secret: MOAMOA_ADMIN_EMAILS (comma-separated exact email allowlist).
// Supabase project keys are read from current key dictionaries, with legacy fallbacks.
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
  let adminClient: ReturnType<typeof createClient> | null = null;
  let currentAction = "unknown";
  let actorEmail = "";
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return reply({ error: "Method not allowed" }, 405);

  try {
    const authHeader = req.headers.get("Authorization") || "";
    if (!authHeader.startsWith("Bearer ")) return reply({ error: "로그인이 필요합니다." }, 401);

    const supabaseUrl = Deno.env.get("SUPABASE_URL");
    const publishableKeys = JSON.parse(Deno.env.get("SUPABASE_PUBLISHABLE_KEYS") || "{}");
    const secretKeys = JSON.parse(Deno.env.get("SUPABASE_SECRET_KEYS") || "{}");
    const anonKey = publishableKeys.default || Deno.env.get("SUPABASE_ANON_KEY");
    const serviceRoleKey = secretKeys.default || Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
    const allowlist = (Deno.env.get("MOAMOA_ADMIN_EMAILS") || "")
      .split(",").map((v) => v.trim().toLowerCase()).filter(Boolean);
    const configuredSuperAdmins = (Deno.env.get("MOAMOA_SUPER_ADMIN_EMAILS") || "")
      .split(",").map((v) => v.trim().toLowerCase()).filter(Boolean);
    if (!supabaseUrl || !anonKey || !serviceRoleKey || allowlist.length === 0) {
      return reply({ error: "관리자 API 서버 설정이 완료되지 않았습니다." }, 500);
    }

    const token = authHeader.slice("Bearer ".length);
    const userClient = createClient(supabaseUrl, anonKey, {
      global: { headers: { Authorization: `Bearer ${token}` } },
      auth: { persistSession: false, autoRefreshToken: false },
    });
    const { data: { user }, error: userError } = await userClient.auth.getUser(token);
    if (userError || !user?.email) return reply({ error: "로그인이 만료되었습니다." }, 401);
    const normalizedEmail = user.email.trim().toLowerCase();
    actorEmail = user.email;

    const admin = createClient(supabaseUrl, serviceRoleKey, {
      auth: { persistSession: false, autoRefreshToken: false },
    });
    adminClient = admin;

    // Seed existing allowlist accounts once without overwriting accounts managed in the UI.
    const seedRows = allowlist.map((email) => ({
      email,
      role: configuredSuperAdmins.includes(email) ? "super_admin" : "admin",
      is_active: true,
    }));
    if (seedRows.length) {
      const { error: seedError } = await admin.from("admin_accounts").upsert(seedRows, {
        onConflict: "email", ignoreDuplicates: true,
      });
      if (seedError) throw seedError;
    }
    if (configuredSuperAdmins.includes(normalizedEmail)) {
      const { error: promoteError } = await admin.from("admin_accounts").upsert({
        email: normalizedEmail, role: "super_admin", is_active: true,
      }, { onConflict: "email" });
      if (promoteError) throw promoteError;
    }
    const { data: adminAccount, error: accountError } = await admin.from("admin_accounts")
      .select("email,role,is_active,capabilities").eq("email", normalizedEmail).maybeSingle();
    if (accountError) throw accountError;
    if (!adminAccount || adminAccount.is_active !== true) {
      const { error: deniedLogError } = await admin.from("admin_security_events").insert({
        email: actorEmail, event_type: "admin_access_denied", result: "denied",
        details: { reason: !adminAccount ? "not_registered" : "inactive_account" },
      });
      if (deniedLogError) console.error("MOAMOA denied security event write failed:", deniedLogError.message);
      return reply({ error: "관리자 권한이 없거나 비활성화된 계정입니다." }, 403);
    }
    const isSuperAdmin = adminAccount.role === "super_admin" &&
      configuredSuperAdmins.includes(normalizedEmail);
    const adminRole = isSuperAdmin ? "super_admin" : "admin";
    const defaultCapabilities = ["members_read", "announcements_manage", "activity_logs_read"];
    const allowedCapabilities = new Set([
      "members_read", "members_edit", "members_ban", "members_delete",
      "data_read", "data_restore", "announcements_manage", "activity_logs_read", "error_logs_read", "security_logs_read", "products_manage", "orders_read", "orders_manage",
      "coupons_manage", "promotions_manage", "site_design_manage",
    ]);
    const adminCapabilities: string[] = isSuperAdmin
      ? [...allowedCapabilities, "admins_manage"]
      : (Array.isArray(adminAccount.capabilities)
          ? adminAccount.capabilities.filter((value: unknown) => typeof value === "string" && allowedCapabilities.has(value as string))
          : defaultCapabilities);
    const body = await req.json();
    const action = String(body.action || "");
    currentAction = action;
    const audit = async (event: string, userId: string | null = null, details: Record<string, unknown> = {}) => {
      const { error } = await admin.from("member_activity_logs").insert({
        user_id: userId, email: actorEmail, action: event,
        details: { actor: "admin", actor_email: actorEmail, admin_role: adminRole, ...details },
      });
      if (error) console.error("MOAMOA audit log write failed:", error.message);
    };

    if (action === "get_admin_info") {
      await audit("관리자 로그인");
      const { error: securityError } = await admin.from("admin_security_events").insert({
        email: actorEmail, event_type: "login_success", result: "success",
        details: { role: adminRole },
      });
      if (securityError) console.error("MOAMOA security event write failed:", securityError.message);
      return reply({
        email: actorEmail,
        role: adminRole,
        capabilities: adminCapabilities,
      });
    }

    const superAdminOnlyActions = new Set([
      "list_admin_accounts", "add_admin_account", "set_admin_active",
      "set_admin_capabilities",
    ]);
    if (!isSuperAdmin && superAdminOnlyActions.has(action)) {
      return reply({ error: "이 작업은 최고 관리자 권한이 필요합니다." }, 403);
    }
    const actionCapability: Record<string, string> = {
      list: "members_read", search: "members_read", update_profile: "members_edit", grant_gacha_tickets: "members_edit",
      ban_user: "members_ban", unban_user: "members_ban", batch_member_action: "members_ban",
      delete_user: "members_delete", list_data: "data_read", restore_data: "data_restore",
      list_announcements: "announcements_manage", save_announcement: "announcements_manage",
      delete_announcement: "announcements_manage", list_activity_logs: "activity_logs_read", list_admin_activity_logs: "activity_logs_read",
      list_error_logs: "error_logs_read", list_security_events: "security_logs_read",
      list_member_activity_logs: "activity_logs_read",
      list_products: "products_manage", save_product: "products_manage", archive_product: "products_manage",
      list_suppliers: "products_manage", save_supplier: "products_manage",
      supplier_settlement_summary: "orders_read", record_supplier_payment: "orders_manage",
      upload_product_image: "products_manage", upload_promotion_image: "promotions_manage", upload_announcement_image: "announcements_manage",
      list_orders: "orders_read", list_order_history: "orders_read", update_order: "orders_manage",
      list_fulfillment_jobs: "orders_read", list_fulfillment_events: "orders_read", update_fulfillment_job: "orders_manage",
      sales_summary: "orders_read", save_order_expenses: "orders_manage", repeat_purchase_summary: "orders_read", coupon_performance_summary: "coupons_manage", purchase_segment_summary: "coupons_manage", list_member_orders: "orders_read", list_product_history: "products_manage",
      member_purchase_summary: "members_read",
      list_coupons: "coupons_manage", save_coupon: "coupons_manage", set_coupon_active: "coupons_manage", list_coupon_redemptions: "coupons_manage",
      list_promotions: "promotions_manage", save_promotion: "promotions_manage", set_promotion_active: "promotions_manage", get_site_design: "site_design_manage", save_site_design: "site_design_manage",
      list_gacha_draws: "data_read", list_attendance: "data_read",
    };
    const requiredCapability = actionCapability[action];
    const hasRequiredCapability = !!requiredCapability && adminCapabilities.includes(requiredCapability);
    const canManageOrdersAndRead = ["list_orders","list_order_history","list_fulfillment_jobs","list_fulfillment_events","sales_summary","supplier_settlement_summary"].includes(action) && adminCapabilities.includes("orders_manage");
    if (!isSuperAdmin && requiredCapability && !hasRequiredCapability && !canManageOrdersAndRead) {
      return reply({ error: "이 작업에 필요한 관리자 권한이 부여되지 않았습니다." }, 403);
    }

    if (action === "list_suppliers") {
      const { data, error } = await admin.from("moamoa_suppliers")
        .select("id,name,contact_name,email,phone,website,order_method,integration_status,production_lead_days,shipping_lead_days,settlement_terms_days,is_active,notes,created_at,updated_at")
        .order("name", { ascending: true }).limit(500);
      if (error) throw error;
      return reply({ suppliers: data || [] });
    }

    if (action === "save_supplier") {
      const id = String(body.id || "").trim();
      const name = String(body.name || "").trim().slice(0, 120);
      const contactName = String(body.contact_name || "").trim().slice(0, 120);
      const email = String(body.email || "").trim().slice(0, 254);
      const phone = String(body.phone || "").trim().slice(0, 40);
      const website = String(body.website || "").trim().slice(0, 500);
      const orderMethod = String(body.order_method || "manual");
      const productionDays = Number(body.production_lead_days ?? 5);
      const shippingDays = Number(body.shipping_lead_days ?? 3);
      const settlementTermsDays = Number(body.settlement_terms_days ?? 0);
      const integrationStatus = String(body.integration_status || "not_started");
      const notes = String(body.notes || "").trim().slice(0, 3000);
      const isActive = body.is_active !== false;
      if (!name || !["manual","email","portal","api"].includes(orderMethod) ||
          !Number.isInteger(productionDays) || productionDays < 0 || productionDays > 365 ||
          !Number.isInteger(shippingDays) || shippingDays < 0 || shippingDays > 90 ||
          !Number.isInteger(settlementTermsDays) || settlementTermsDays < 0 || settlementTermsDays > 365 ||
          !["not_started","applied","approved_dev","mapping","test_passed","production_approved"].includes(integrationStatus) ||
          (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) ||
          (website && !/^https:\/\//i.test(website))) {
        return reply({ error: "업체명·연락처·주문 방식·예상 제작/배송 기간을 확인해 주세요." }, 400);
      }
      const values = { name, contact_name: contactName, email, phone, website, order_method: orderMethod,
        production_lead_days: productionDays, shipping_lead_days: shippingDays, settlement_terms_days: settlementTermsDays,
        integration_status: integrationStatus, notes, is_active: isActive,
        updated_at: new Date().toISOString() };
      const result = id
        ? await admin.from("moamoa_suppliers").update(values).eq("id", id).select("*").maybeSingle()
        : await admin.from("moamoa_suppliers").insert(values).select("*").single();
      if (result.error) throw result.error;
      if (!result.data) return reply({ error: "저장할 제작업체를 찾을 수 없습니다." }, 404);
      await audit(id ? "제작업체 수정" : "제작업체 등록", null, { supplier_id: result.data.id, name });
      return reply({ saved: true, supplier: result.data });
    }

    if (action === "supplier_settlement_summary") {
      const [supplierResult,jobResult,paymentResult]=await Promise.all([
        admin.from("moamoa_suppliers").select("id,name,is_active,settlement_terms_days").order("name",{ascending:true}).limit(500),
        admin.from("moamoa_fulfillment_jobs").select("id,order_id,product_id,supplier_id,product_name,supplier_sku,quantity,supplier_unit_cost_krw,status,supplier_order_reference,created_at,submitted_at,moamoa_suppliers(name),moamoa_orders(order_number)").order("created_at",{ascending:false}).limit(1000),
        admin.from("moamoa_supplier_payments").select("id,supplier_id,fulfillment_job_id,amount_krw,paid_at,payment_reference,note,actor_email,created_at").order("paid_at",{ascending:false}).limit(2000)
      ]);
      if(supplierResult.error)throw supplierResult.error;
      if(jobResult.error)throw jobResult.error;
      if(paymentResult.error)throw paymentResult.error;
      const eligible=new Set(["submitted","accepted","producing","ready_to_ship","shipped","delivered"]);
      const paidByJob=new Map<string,number>(),paidBySupplier=new Map<string,number>();
      for(const payment of paymentResult.data||[]){
        paidByJob.set(payment.fulfillment_job_id,(paidByJob.get(payment.fulfillment_job_id)||0)+Number(payment.amount_krw||0));
        paidBySupplier.set(payment.supplier_id,(paidBySupplier.get(payment.supplier_id)||0)+Number(payment.amount_krw||0));
      }
      const summaries=new Map<string,any>();
      for(const supplier of supplierResult.data||[])summaries.set(supplier.id,{
        supplier_id:supplier.id,supplier_name:supplier.name,is_active:supplier.is_active,
        job_count:0,order_count:0,payable_krw:0,paid_krw:paidBySupplier.get(supplier.id)||0,
        unpaid_krw:0,missing_cost_jobs:0,overdue_jobs:0,overdue_krw:0,orders:new Set<string>()
      });
      const jobs=(jobResult.data||[]).map((job:any)=>{
        const paid=paidByJob.get(job.id)||0,unitCost=Number(job.supplier_unit_cost_krw)||0;
        const qty=Number(job.quantity)||0,hasPayments=paid>0;
        const payableStatus=eligible.has(job.status)||hasPayments||(job.status==="issue"&&!!job.submitted_at);
        const supplier=supplierResult.data?.find((item:any)=>item.id===job.supplier_id);
        const terms=Number(supplier?.settlement_terms_days)||0;
        const baseDate=job.submitted_at?new Date(job.submitted_at):null;
        const dueDate=terms>0&&baseDate?new Date(baseDate.getTime()+terms*86400000):null;
        const daysOverdue=dueDate?Math.max(0,Math.floor((Date.now()-dueDate.getTime())/86400000)):0;
        const costRegistered=unitCost>0&&qty>0;
        const estimated=payableStatus&&costRegistered?unitCost*qty:0;
        const supplierName=job.moamoa_suppliers?.name||"업체 미지정";
        if(job.supplier_id&&payableStatus){
          const summary=summaries.get(job.supplier_id);
          if(summary){
            summary.job_count++;
            if(job.order_id)summary.orders.add(job.order_id);
            summary.payable_krw+=estimated;
            if(!costRegistered)summary.missing_cost_jobs++;
            const outstanding=Math.max(0,estimated-paid);
            if(daysOverdue>0&&outstanding>0){summary.overdue_jobs++;summary.overdue_krw+=outstanding;}
          }
        }
        return {id:job.id,order_id:job.order_id,order_number:job.moamoa_orders?.order_number||"",
          supplier_id:job.supplier_id,supplier_name:supplierName,product_name:job.product_name,
          quantity:qty,status:job.status,supplier_unit_cost_krw:unitCost,
          payable_krw:estimated,paid_krw:paid,unpaid_krw:Math.max(0,estimated-paid),
          cost_registered:costRegistered,created_at:job.created_at,submitted_at:job.submitted_at,due_date:dueDate?dueDate.toISOString().slice(0,10):null,days_overdue:daysOverdue};
      });
      const suppliers=Array.from(summaries.values()).map((row:any)=>{
        row.order_count=row.orders.size;delete row.orders;
        row.unpaid_krw=Math.max(0,row.payable_krw-row.paid_krw);
        row.overpaid_krw=Math.max(0,row.paid_krw-row.payable_krw);
        return row;
      }).sort((a:any,b:any)=>b.unpaid_krw-a.unpaid_krw);
      const jobsById=new Map(jobs.map((job:any)=>[job.id,job]));
      const monthlyMap=new Map<string,any>();
      for(const job of jobs){
        const date=job.submitted_at||job.created_at;
        const month=date?String(date).slice(0,7):"미발주";
        const key=(job.supplier_id||"unknown")+"|"+month;
        const row=monthlyMap.get(key)||{supplier_id:job.supplier_id,supplier_name:job.supplier_name,month,
          payable_krw:0,paid_krw:0,unpaid_krw:0,overdue_krw:0,job_count:0};
        row.job_count++;
        row.payable_krw+=Number(job.payable_krw)||0;
        row.unpaid_krw+=Number(job.unpaid_krw)||0;
        if(Number(job.days_overdue)>0)row.overdue_krw+=Number(job.unpaid_krw)||0;
        monthlyMap.set(key,row);
      }
      const monthlyPayments=new Map<string,number>();
      for(const payment of paymentResult.data||[]){
        const month=String(payment.paid_at||"").slice(0,7);
        const key=String(payment.supplier_id||"")+"|"+month;
        if(month)monthlyPayments.set(key,(monthlyPayments.get(key)||0)+Number(payment.amount_krw||0));
      }
      const monthly=Array.from(monthlyMap.values()).map((row:any)=>({
        ...row,paid_krw:monthlyPayments.get(String(row.supplier_id||"")+"|"+row.month)||0
      })).sort((a:any,b:any)=>b.month.localeCompare(a.month)||String(a.supplier_name).localeCompare(String(b.supplier_name)));
      const payments=(paymentResult.data||[]).map((payment:any)=>{
        const job=jobsById.get(payment.fulfillment_job_id) as any;
        return {...payment,supplier_name:suppliers.find((supplier:any)=>supplier.id===payment.supplier_id)?.name||"업체",
          order_number:job?.order_number||"",product_name:job?.product_name||""};
      });
      await audit("제작업체별 정산 현황 조회",null,{supplier_count:suppliers.length,job_count:jobs.length,payment_count:payments.length});
      return reply({suppliers,jobs,payments,monthly,
        jobs_limited:(jobResult.data||[]).length>=1000,payments_limited:(paymentResult.data||[]).length>=2000});
    }

    if (action === "record_supplier_payment") {
      const jobId=String(body.fulfillment_job_id||"").trim();
      const amount=Number(body.amount_krw);
      const paidAt=String(body.paid_at||"").trim();
      const reference=String(body.payment_reference||"").trim().slice(0,160);
      const note=String(body.note||"").trim().slice(0,500);
      const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
      if(!uuid.test(jobId)||!Number.isSafeInteger(amount)||amount<=0||amount>2000000000||!/^\d{4}-\d{2}-\d{2}$/.test(paidAt)||Number.isNaN(Date.parse(paidAt+"T00:00:00Z")))
        return reply({error:"제작 작업, 지급 금액, 실제 지급일을 확인해 주세요."},400);
      const {data,error}=await admin.rpc("record_moamoa_supplier_payment",{
        p_fulfillment_job_id:jobId,p_amount_krw:amount,p_paid_at:paidAt,
        p_payment_reference:reference,p_note:note,p_actor_email:actorEmail
      });
      if(error){
        const message=String(error.message||"");
        if(message.includes("미지급 잔액")||message.includes("지급 등록")||message.includes("제작 단가")||message.includes("제작업체가"))return reply({error:message},409);
        throw error;
      }
      await audit("제작업체 실제 지급 내역 기록",null,{fulfillment_job_id:jobId,amount_krw:amount,paid_at:paidAt,payment_id:data?.payment_id});
      return reply({saved:true,payment:data});
    }

    if (action === "list_products") {
      const { data, error } = await admin.from("moamoa_products")
        .select("id,sku,name,description,price_krw,stock_quantity,fulfillment_mode,supplier_id,supplier_sku,supplier_cost_krw,image_url,category,gallery_urls,option_groups,is_active,created_at,updated_at")
        .order("updated_at", { ascending: false }).limit(500);
      if (error) throw error;
      return reply({ products: data || [] });
    }

    if (action === "upload_product_image" || action === "upload_promotion_image" || action === "upload_announcement_image") {
      const fileName = String(body.file_name || "").trim().slice(0, 160);
      const contentType = String(body.content_type || "").trim().toLowerCase();
      const encoded = String(body.file_base64 || "");
      const mimeExtensions: Record<string, string> = {
        "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
      };
      if (!fileName || !mimeExtensions[contentType] || !encoded ||
          encoded.length > 4_194_304 || !/^[A-Za-z0-9+/]+={0,2}$/.test(encoded)) {
        return reply({ error: "JPG, PNG 또는 WebP 이미지 파일을 선택해 주세요. (최대 3MB)" }, 400);
      }
      let bytes: Uint8Array;
      try {
        const binary = atob(encoded);
        bytes = Uint8Array.from(binary, (character) => character.charCodeAt(0));
      } catch {
        return reply({ error: "이미지 데이터 형식이 올바르지 않습니다." }, 400);
      }
      if (!bytes.length || bytes.length > 3 * 1024 * 1024) {
        return reply({ error: "이미지 파일은 3MB 이하여야 합니다." }, 400);
      }
      const isJpeg = contentType === "image/jpeg" && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
      const isPng = contentType === "image/png" && bytes.length >= 8 &&
        bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47 &&
        bytes[4] === 0x0d && bytes[5] === 0x0a && bytes[6] === 0x1a && bytes[7] === 0x0a;
      const isWebp = contentType === "image/webp" && bytes.length >= 12 &&
        String.fromCharCode(...bytes.slice(0, 4)) === "RIFF" &&
        String.fromCharCode(...bytes.slice(8, 12)) === "WEBP";
      if (!isJpeg && !isPng && !isWebp) {
        return reply({ error: "파일 내용과 이미지 형식이 일치하지 않습니다." }, 400);
      }
      const folder = action === "upload_announcement_image" ? "character-news" : action === "upload_promotion_image" ? "promotions" : "products";
      const objectPath = `${folder}/${crypto.randomUUID()}.${mimeExtensions[contentType]}`;
      const { error: uploadError } = await admin.storage.from("moamoa-product-images")
        .upload(objectPath, bytes, { contentType, upsert: false, cacheControl: "31536000" });
      if (uploadError) throw uploadError;
      const { data: publicData } = admin.storage.from("moamoa-product-images").getPublicUrl(objectPath);
      await audit(action === "upload_announcement_image" ? "캐릭터 소식 이미지 업로드" : action === "upload_promotion_image" ? "배너 이미지 업로드" : "상품 이미지 업로드", null, { object_path: objectPath, content_type: contentType, size_bytes: bytes.length });
      return reply({ uploaded: true, path: objectPath, image_url: publicData.publicUrl });
    }

    if (action === "save_product") {
      const id = String(body.id || "").trim();
      const sku = String(body.sku || "").trim().toUpperCase();
      const name = String(body.name || "").trim();
      const description = String(body.description || "").trim();
      const price = Number(body.price_krw);
      const stock = Number(body.stock_quantity ?? 0);
      const fulfillmentMode = String(body.fulfillment_mode || "made_to_order");
      const supplierId = String(body.supplier_id || "").trim() || null;
      const supplierSku = String(body.supplier_sku || "").trim().slice(0, 120);
      const supplierCost = Number(body.supplier_cost_krw ?? 0);
      const imageUrl = String(body.image_url || "").trim();
      const category = String(body.category || "기타").trim();
      const galleryUrls = Array.isArray(body.gallery_urls) ? body.gallery_urls : [];
      const optionGroups = Array.isArray(body.option_groups) ? body.option_groups : [];
      const validGallery = galleryUrls.length <= 8 && galleryUrls.every((url: unknown) => typeof url === "string" && url.length <= 2048 && /^https:\/\//i.test(url));
      const validOptions = optionGroups.length <= 8 && optionGroups.every((group: any) =>
        group && typeof group === "object" && typeof group.name === "string" && group.name.trim().length >= 1 && group.name.length <= 30 &&
        typeof group.required === "boolean" && Array.isArray(group.choices) && group.choices.length >= 1 && group.choices.length <= 20 &&
        group.choices.every((choice: any) => choice && typeof choice.name === "string" && choice.name.trim().length >= 1 && choice.name.length <= 40 &&
          Number.isSafeInteger(choice.price_delta_krw ?? 0) && (choice.price_delta_krw ?? 0) >= 0 && (choice.price_delta_krw ?? 0) <= 1000000));
      const isActive = body.is_active !== false;
      if (!/^[A-Z0-9][A-Z0-9_-]{1,39}$/.test(sku) || !name || name.length > 120 || category.length < 1 || category.length > 50 ||
          !validGallery || !validOptions ||
          description.length > 3000 || !Number.isSafeInteger(price) || price < 0 ||
          !Number.isSafeInteger(stock) || stock < 0 || stock > 10000000 ||
          !["made_to_order","stocked"].includes(fulfillmentMode) ||
          (supplierId && !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(supplierId)) ||
          !Number.isSafeInteger(supplierCost) || supplierCost < 0 || supplierCost > 2000000000 ||
          (imageUrl && !/^https:\/\//i.test(imageUrl))) {
        return reply({ error: "상품 코드·이름·가격·재고·이미지 URL 형식을 확인해 주세요." }, 400);
      }
      let before: Record<string, unknown> | null = null;
      if (id) {
        const { data: current, error: currentError } = await admin.from("moamoa_products").select("id,sku,name,category,gallery_urls,option_groups,price_krw,stock_quantity,fulfillment_mode,supplier_id,supplier_sku,supplier_cost_krw,is_active").eq("id", id).maybeSingle();
        if (currentError) throw currentError;
        if (!current) return reply({ error: "수정할 상품을 찾을 수 없습니다." }, 404);
        before = current;
      }
      if (supplierId) {
        const { data: supplier, error: supplierError } = await admin.from("moamoa_suppliers").select("id").eq("id", supplierId).eq("is_active", true).maybeSingle();
        if (supplierError) throw supplierError;
        if (!supplier) return reply({ error: "활성 상태의 제작업체를 선택해 주세요." }, 400);
      }
      const values = { sku, name, description, category, gallery_urls: galleryUrls, option_groups: optionGroups, price_krw: price, stock_quantity: stock,
        fulfillment_mode: fulfillmentMode, supplier_id: supplierId, supplier_sku: supplierSku,
        supplier_cost_krw: supplierCost, image_url: imageUrl, is_active: isActive, updated_at: new Date().toISOString() };
      const result = id
        ? await admin.from("moamoa_products").update(values).eq("id", id).select("id,sku,name,price_krw,stock_quantity,fulfillment_mode,supplier_id,supplier_sku,supplier_cost_krw,is_active").maybeSingle()
        : await admin.from("moamoa_products").insert(values).select("id,sku,name,price_krw,stock_quantity,fulfillment_mode,supplier_id,supplier_sku,supplier_cost_krw,is_active").single();
      if (result.error) throw result.error;
      if (!result.data) return reply({ error: "수정할 상품을 찾을 수 없습니다." }, 404);
      await audit(id ? "상품 수정" : "상품 등록", null, { product_id: result.data.id, sku, before,
        after: { sku: result.data.sku, name: result.data.name, category: result.data.category, gallery_urls: result.data.gallery_urls, option_groups: result.data.option_groups, price_krw: result.data.price_krw,
          stock_quantity: result.data.stock_quantity, fulfillment_mode: result.data.fulfillment_mode,
          supplier_id: result.data.supplier_id, supplier_sku: result.data.supplier_sku,
          supplier_cost_krw: result.data.supplier_cost_krw, is_active: result.data.is_active } });
      return reply({ saved: true, product: result.data });
    }

    if (action === "archive_product") {
      const id = String(body.id || "").trim();
      if (!id) return reply({ error: "상품 ID가 필요합니다." }, 400);
      const { data: before, error: readError } = await admin.from("moamoa_products").select("id,sku,name,price_krw,stock_quantity,is_active").eq("id", id).maybeSingle();
      if (readError) throw readError;
      if (!before) return reply({ error: "상품을 찾을 수 없습니다." }, 404);
      const { data, error } = await admin.from("moamoa_products").update({ is_active: false, updated_at: new Date().toISOString() }).eq("id", id).eq("is_active", true).select("id,sku,name,price_krw,stock_quantity,is_active").maybeSingle();
      if (error) throw error;
      if (!data) return reply({ error: "상품 상태가 이미 변경됐습니다. 새로고침해 주세요." }, 409);
      await audit("상품 판매 중지", null, { product_id: id, before, after: { sku: data.sku, name: data.name, price_krw: data.price_krw, stock_quantity: data.stock_quantity, is_active: data.is_active } });
      return reply({ archived: true, product: data });
    }

    if (action === "list_fulfillment_jobs") {
      const { data, error } = await admin.from("moamoa_fulfillment_jobs")
        .select("id,order_id,product_id,supplier_id,product_name,supplier_sku,quantity,supplier_unit_cost_krw,status,supplier_order_reference,tracking_company,tracking_number,submitted_at,shipped_at,delivered_at,last_error,created_at,updated_at,moamoa_suppliers(name,production_lead_days,shipping_lead_days),moamoa_orders(order_number,customer_name,customer_email,customer_phone,shipping_postcode,shipping_address,shipping_address_detail)")
        .order("created_at", { ascending: false }).limit(500);
      if (error) throw error;
      return reply({ jobs: data || [] });
    }

    if (action === "list_fulfillment_events") {
      const jobId = String(body.job_id || "").trim();
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(jobId)) {
        return reply({ error: "올바른 제작 작업 ID가 필요합니다." }, 400);
      }
      const { data, error } = await admin.from("moamoa_fulfillment_events")
        .select("id,event_type,message,metadata,created_at")
        .eq("fulfillment_job_id", jobId).order("created_at", { ascending: false }).limit(100);
      if (error) throw error;
      await audit("제작·배송 작업 이력 조회", null, { fulfillment_job_id: jobId, count: (data || []).length });
      return reply({ events: data || [], limited: true });
    }

    if (action === "update_fulfillment_job") {
      const id = String(body.id || "").trim();
      const nextStatus = String(body.status || "").trim();
      const reference = String(body.supplier_order_reference || "").trim().slice(0, 160);
      const trackingCompany = String(body.tracking_company || "").trim().slice(0, 80);
      const trackingNumber = String(body.tracking_number || "").trim().slice(0, 120);
      const note = String(body.message || "").trim().slice(0, 500);
      const requestedSupplierId = Object.prototype.hasOwnProperty.call(body, "supplier_id") ? (String(body.supplier_id || "").trim() || null) : undefined;
      const allowed = new Set(["awaiting_supplier","submitted","accepted","producing","ready_to_ship","shipped","delivered","issue","cancelled"]);
      if (!id || !allowed.has(nextStatus)) return reply({ error: "제작 작업 ID 또는 상태가 올바르지 않습니다." }, 400);
      if (nextStatus === "shipped" && (!trackingCompany || !/^[A-Za-z0-9-]{6,40}$/.test(trackingNumber.replace(/\s/g, "")))) {
        return reply({ error: "업체 출고에는 택배사와 6~40자리 운송장 번호가 필요합니다." }, 400);
      }
      const { data: current, error: readError } = await admin.from("moamoa_fulfillment_jobs")
        .select("id,status,product_name,order_id,supplier_id").eq("id", id).maybeSingle();
      if (readError) throw readError;
      if (!current) return reply({ error: "제작 작업을 찾을 수 없습니다." }, 404);
      if ((nextStatus==="cancelled" || (requestedSupplierId!==undefined && requestedSupplierId!==current.supplier_id))) {
        const {count,error:paymentCheckError}=await admin.from("moamoa_supplier_payments")
          .select("id",{count:"exact",head:true}).eq("fulfillment_job_id",id);
        if(paymentCheckError)throw paymentCheckError;
        if((count||0)>0)return reply({error:"실제 지급 기록이 있는 작업은 취소하거나 제작업체를 변경할 수 없습니다."},409);
      }
      let nextSupplierId = requestedSupplierId === undefined ? current.supplier_id : requestedSupplierId;
      if (nextSupplierId && !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(nextSupplierId)) {
        return reply({ error: "제작업체 ID 형식이 올바르지 않습니다." }, 400);
      }
      if (requestedSupplierId && nextSupplierId) {
        const { data: supplier, error: supplierError } = await admin.from("moamoa_suppliers")
          .select("id").eq("id", nextSupplierId).eq("is_active", true).maybeSingle();
        if (supplierError) throw supplierError;
        if (!supplier) return reply({ error: "활성 상태의 제작업체를 선택해 주세요." }, 400);
      }
      if (["awaiting_supplier","submitted","accepted","producing","ready_to_ship","shipped","delivered"].includes(nextStatus) && !nextSupplierId) {
        return reply({ error: "업체 발주·제작·출고 상태로 변경하기 전에 제작업체를 먼저 지정해 주세요." }, 400);
      }
      const transitions: Record<string,string[]> = {
        needs_supplier:["awaiting_supplier","cancelled"], awaiting_supplier:["submitted","issue","cancelled"],
        submitted:["accepted","issue","cancelled"], accepted:["producing","issue","cancelled"],
        producing:["ready_to_ship","issue"], ready_to_ship:["shipped","issue"],
        shipped:["delivered","issue"], delivered:[], issue:["awaiting_supplier","submitted","accepted","producing","ready_to_ship","shipped","cancelled"],
        cancelled:[]
      };
      if (!(transitions[current.status] || []).includes(nextStatus) && current.status !== nextStatus) {
        return reply({ error: "허용되지 않는 제작·배송 상태 변경입니다." }, 409);
      }
      const now = new Date().toISOString();
      const patch: Record<string,unknown> = { status: nextStatus, supplier_order_reference: reference,
        tracking_company: trackingCompany, tracking_number: trackingNumber, last_error: nextStatus === "issue" ? note : "",
        updated_at: now };
      if (requestedSupplierId !== undefined) patch.supplier_id = requestedSupplierId;
      if (nextStatus === "submitted") patch.submitted_at = now;
      if (nextStatus === "shipped") patch.shipped_at = now;
      if (nextStatus === "delivered") patch.delivered_at = now;
      const { data: changed, error } = await admin.from("moamoa_fulfillment_jobs").update(patch)
        .eq("id", id).eq("status", current.status).select("id,status").maybeSingle();
      if (error) throw error;
      if (!changed) return reply({ error: "작업 상태가 먼저 변경됐습니다. 새로고침해 주세요." }, 409);
      const { error: eventError } = await admin.from("moamoa_fulfillment_events").insert({
        fulfillment_job_id: id, event_type: nextStatus, message: note || ("상태 변경: " + nextStatus),
        metadata: { actor_email: actorEmail, supplier_id: nextSupplierId, supplier_order_reference: reference, tracking_company: trackingCompany, tracking_number: trackingNumber }
      });
      if (eventError) throw eventError;

      // Keep the customer's order page in sync with the supplier's actual shipment.
      // For multi-item orders, only mark the whole order shipped/delivered when every
      // fulfillment job has reached that milestone.
      if (["submitted","accepted","producing","ready_to_ship"].includes(nextStatus)) {
        const { error: preparingError } = await admin.from("moamoa_orders")
          .update({ status: "preparing", updated_at: now })
          .eq("id", current.order_id).eq("status", "paid");
        if (preparingError) throw preparingError;
      }
      if (["shipped","delivered"].includes(nextStatus)) {
        const { data: allJobs, error: jobsError } = await admin.from("moamoa_fulfillment_jobs")
          .select("status,tracking_company,tracking_number").eq("order_id", current.order_id);
        if (jobsError) throw jobsError;
        const jobs = allJobs || [];
        const allShipped = jobs.length > 0 && jobs.every((job: {status:string}) => ["shipped","delivered"].includes(job.status));
        const allDelivered = jobs.length > 0 && jobs.every((job: {status:string}) => job.status === "delivered");
        if (allDelivered) {
          const { error: orderError } = await admin.from("moamoa_orders")
            .update({ status: "delivered", updated_at: now })
            .eq("id", current.order_id).eq("status", "shipped");
          if (orderError) throw orderError;
        } else if (allShipped) {
          const firstTracking = jobs.find((job: {tracking_number:string}) => !!job.tracking_number);
          const { error: orderError } = await admin.from("moamoa_orders")
            .update({ status: "shipped", tracking_company: firstTracking?.tracking_company || trackingCompany,
              tracking_number: firstTracking?.tracking_number || trackingNumber, updated_at: now })
            .eq("id", current.order_id).in("status", ["paid","preparing"]);
          if (orderError) throw orderError;
        }
      }
      await audit("외부 제작·배송 상태 변경", null, { fulfillment_job_id: id, order_id: current.order_id,
        product_name: current.product_name, from: current.status, to: nextStatus });
      return reply({ updated: true, id, status: nextStatus });
    }

    if (action === "list_orders") {
      const page = Math.max(1, Math.min(10000, Math.floor(Number(body.page) || 1)));
      const perPage = Math.max(1, Math.min(200, Math.floor(Number(body.perPage) || 100)));
      const status = String(body.status || "").trim();
      const search = String(body.search || "").trim().slice(0, 100);
      const fromDate = String(body.from_date || "").trim();
      const toDate = String(body.to_date || "").trim();
      const validDate = (value: string) => {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
        const parsed = new Date(value + "T00:00:00.000Z");
        return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
      };
      if (search && !/^[\p{L}\p{N}\s@._-]+$/u.test(search)) {
        return reply({ error: "검색어에는 한글·영문·숫자·공백·@ . _ - 만 사용할 수 있습니다." }, 400);
      }
      if ((fromDate && !validDate(fromDate)) || (toDate && !validDate(toDate))) {
        return reply({ error: "날짜는 YYYY-MM-DD 형식의 올바른 날짜로 입력해 주세요." }, 400);
      }
      if (fromDate && toDate && fromDate > toDate) {
        return reply({ error: "시작일은 종료일보다 늦을 수 없습니다." }, 400);
      }
      let query = admin.from("moamoa_orders")
        .select("id,order_number,user_id,customer_name,customer_email,customer_phone,shipping_postcode,shipping_address,shipping_address_detail,items,subtotal_amount_krw,discount_amount_krw,coupon_id,coupon_code,total_amount_krw,status,payment_provider,payment_status,tracking_company,tracking_number,customer_note,admin_note,created_at,updated_at", { count: "exact" });
      if (status) query = query.eq("status", status);
      if (search) {
        const pattern = `%${search}%`;
        query = query.or(`order_number.ilike.${pattern},customer_name.ilike.${pattern},customer_email.ilike.${pattern}`);
      }
      if (fromDate) query = query.gte("created_at", fromDate + "T00:00:00.000Z");
      if (toDate) {
        const nextDate = new Date(toDate + "T00:00:00.000Z");
        nextDate.setUTCDate(nextDate.getUTCDate() + 1);
        query = query.lt("created_at", nextDate.toISOString());
      }
      const start = (page - 1) * perPage;
      const { data, error, count } = await query.order("created_at", { ascending: false }).range(start, start + perPage - 1);
      if (error) throw error;
      await audit("주문 목록 조회", null, { count: (data || []).length, page, has_search: !!search, from_date: fromDate || null, to_date: toDate || null });
      return reply({ orders: data || [], page, perPage, total: count ?? 0 });
    }

    if (action === "coupon_performance_summary") {
      const fromDate=String(body.from_date||"").trim(),toDate=String(body.to_date||"").trim();
      const validDate=(value:string)=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const d=new Date(value+"T00:00:00.000Z");return !Number.isNaN(d.getTime())&&d.toISOString().slice(0,10)===value;};
      if((fromDate&&!validDate(fromDate))||(toDate&&!validDate(toDate))||(fromDate&&toDate&&fromDate>toDate))
        return reply({error:"쿠폰 성과 조회 기간을 확인해 주세요."},400);
      let query=admin.from("moamoa_coupon_redemptions")
        .select("coupon_code,discount_amount_krw,status,created_at").eq("status","redeemed");
      if(fromDate)query=query.gte("created_at",fromDate+"T00:00:00.000Z");
      if(toDate){const next=new Date(toDate+"T00:00:00.000Z");next.setUTCDate(next.getUTCDate()+1);query=query.lt("created_at",next.toISOString());}
      const redemptions:any[]=[];let offset=0;const pageSize=1000;
      while(offset<20000){
        const {data,error}=await query.order("created_at",{ascending:false}).range(offset,offset+pageSize-1);
        if(error)throw error;const batch=data||[];redemptions.push(...batch);
        if(batch.length<pageSize)break;offset+=pageSize;
      }
      const grouped=new Map<string,{coupon_code:string;redemptions:number;discount_krw:number}>();
      let totalDiscount=0;
      for(const row of redemptions){
        const code=String(row.coupon_code||"쿠폰");
        const discount=Math.max(0,Number(row.discount_amount_krw)||0);
        totalDiscount+=discount;
        const item=grouped.get(code)||{coupon_code:code,redemptions:0,discount_krw:0};
        item.redemptions++;item.discount_krw+=discount;grouped.set(code,item);
      }
      const rows=[...grouped.values()].sort((a,b)=>b.redemptions-a.redemptions);
      await audit("쿠폰 성과 통계 조회",null,{redemptions:redemptions.length,discount_krw:totalDiscount,from_date:fromDate||null,to_date:toDate||null});
      return reply({redemptions:redemptions.length,total_discount_krw:totalDiscount,coupons:rows,
        from_date:fromDate||null,to_date:toDate||null,truncated:redemptions.length>=20000});
    }
    if (action === "repeat_purchase_summary") {
      const fromDate=String(body.from_date||"").trim(),toDate=String(body.to_date||"").trim();
      const validDate=(value:string)=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const d=new Date(value+"T00:00:00.000Z");return !Number.isNaN(d.getTime())&&d.toISOString().slice(0,10)===value;};
      if((fromDate&&!validDate(fromDate))||(toDate&&!validDate(toDate))||(fromDate&&toDate&&fromDate>toDate))
        return reply({error:"재구매 분석 조회 기간을 확인해 주세요."},400);
      let query=admin.from("moamoa_orders").select("user_id,total_amount_krw,status,created_at")
        .in("status",["paid","preparing","shipped","delivered"]);
      if(fromDate)query=query.gte("created_at",fromDate+"T00:00:00.000Z");
      if(toDate){const next=new Date(toDate+"T00:00:00.000Z");next.setUTCDate(next.getUTCDate()+1);query=query.lt("created_at",next.toISOString());}
      const orders:any[]=[];let offset=0;const pageSize=1000;
      while(offset<20000){
        const {data,error}=await query.order("created_at",{ascending:false}).range(offset,offset+pageSize-1);
        if(error)throw error;const batch=data||[];orders.push(...batch);
        if(batch.length<pageSize)break;offset+=pageSize;
      }
      const customers=new Map<string,{orders:number;sales:number}>();
      let totalSales=0;
      for(const row of orders){
        const amount=Math.max(0,Number(row.total_amount_krw)||0);totalSales+=amount;
        if(!row.user_id)continue;
        const item=customers.get(row.user_id)||{orders:0,sales:0};
        item.orders++;item.sales+=amount;customers.set(row.user_id,item);
      }
      const customerRows=[...customers.values()];
      const repeat=customerRows.filter(item=>item.orders>=2);
      const oneTime=customerRows.filter(item=>item.orders===1);
      const twoOrder=customerRows.filter(item=>item.orders===2);
      const threeToFourOrder=customerRows.filter(item=>item.orders>=3&&item.orders<=4);
      const fivePlusOrder=customerRows.filter(item=>item.orders>=5);
      const fiveToNineOrder=customerRows.filter(item=>item.orders>=5&&item.orders<=9);
      const tenPlusOrder=customerRows.filter(item=>item.orders>=10);
      const segmentSales=(rows:{orders:number;sales:number}[])=>rows.reduce((sum,item)=>sum+item.sales,0);
      const uniqueCustomers=customers.size,repeatCustomers=repeat.length;
      const memberOrderCount=customerRows.reduce((sum,item)=>sum+item.orders,0);
      const repeatOrderCount=repeat.reduce((sum,item)=>sum+item.orders,0);
      const repeatSales=repeat.reduce((sum,item)=>sum+item.sales,0);
      const oneTimeSales=oneTime.reduce((sum,item)=>sum+item.sales,0);
      const averageOrdersPerCustomer=uniqueCustomers?Math.round(memberOrderCount/uniqueCustomers*100)/100:0;
      const repeatSalesShare=totalSales?Math.round(repeatSales/totalSales*1000)/10:0;
      const repeatOrderShare=memberOrderCount?Math.round(repeatOrderCount/memberOrderCount*1000)/10:0;
      await audit("재구매 분석 조회",null,{unique_customers:uniqueCustomers,repeat_customers:repeatCustomers,from_date:fromDate||null,to_date:toDate||null});
      return reply({total_order_count:orders.length,total_sales_krw:totalSales,
        unique_customers:uniqueCustomers,repeat_customers:repeatCustomers,
        one_time_customers:oneTime.length,member_order_count:memberOrderCount,
        average_orders_per_customer:averageOrdersPerCustomer,
        repeat_rate:uniqueCustomers?Math.round(repeatCustomers/uniqueCustomers*1000)/10:0,
        repeat_order_count:repeatOrderCount,repeat_order_share:repeatOrderShare,
        repeat_sales_krw:repeatSales,repeat_sales_share:repeatSalesShare,
        one_time_sales_krw:oneTimeSales,
        two_order_customers:twoOrder.length,two_order_sales_krw:segmentSales(twoOrder),
        three_to_four_order_customers:threeToFourOrder.length,three_to_four_order_sales_krw:segmentSales(threeToFourOrder),
        five_plus_order_customers:fivePlusOrder.length,five_plus_order_sales_krw:segmentSales(fivePlusOrder),
        five_to_nine_order_customers:fiveToNineOrder.length,five_to_nine_order_sales_krw:segmentSales(fiveToNineOrder),
        ten_plus_order_customers:tenPlusOrder.length,ten_plus_order_sales_krw:segmentSales(tenPlusOrder),
        from_date:fromDate||null,to_date:toDate||null,truncated:orders.length>=20000});
    }


    if (action === "save_order_expenses") {
      const orderId=String(body.order_id||"").trim();
      const validId=/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
      const shipping=Number(body.shipping_cost_krw),payment=Number(body.payment_fee_krw),other=Number(body.other_cost_krw);
      const note=String(body.note||"").trim().slice(0,1000);
      if(!validId.test(orderId)||![shipping,payment,other].every(value=>Number.isSafeInteger(value)&&value>=0&&value<=2000000000))
        return reply({error:"주문 ID와 각 비용 금액(0원 이상 정수)을 확인해 주세요."},400);
      const {data:order,error:orderError}=await admin.from("moamoa_orders").select("id,order_number,status").eq("id",orderId).maybeSingle();
      if(orderError)throw orderError;
      if(!order)return reply({error:"비용을 등록할 주문을 찾을 수 없습니다."},404);
      if(!["paid","preparing","shipped","delivered"].includes(order.status))
        return reply({error:"결제 완료 이후의 주문에만 실제 비용을 등록할 수 있습니다."},409);
      const {data,error}=await admin.from("moamoa_order_expenses").upsert({
        order_id:orderId,shipping_cost_krw:shipping,payment_fee_krw:payment,other_cost_krw:other,note,
        updated_at:new Date().toISOString()
      },{onConflict:"order_id"}).select("order_id,shipping_cost_krw,payment_fee_krw,other_cost_krw,note,updated_at").single();
      if(error)throw error;
      await audit("주문별 실제 운영 비용 등록",null,{order_id:orderId,order_number:order.order_number,
        shipping_cost_krw:shipping,payment_fee_krw:payment,other_cost_krw:other});
      return reply({saved:true,expenses:data});
    }

    if (action === "sales_summary") {
      const fromDate=String(body.from_date||"").trim(), toDate=String(body.to_date||"").trim();
      const validDate=(value:string)=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;const d=new Date(value+"T00:00:00.000Z");return !Number.isNaN(d.getTime())&&d.toISOString().slice(0,10)===value;};
      if((fromDate&&!validDate(fromDate))||(toDate&&!validDate(toDate))||(fromDate&&toDate&&fromDate>toDate))return reply({error:"매출 조회 기간은 올바른 YYYY-MM-DD 형식으로 입력해 주세요."},400);
      let query=admin.from("moamoa_orders").select("id,order_number,customer_name,items,subtotal_amount_krw,discount_amount_krw,total_amount_krw,status,created_at").in("status",["paid","preparing","shipped","delivered"]);
      if(fromDate)query=query.gte("created_at",fromDate+"T00:00:00.000Z");
      if(toDate){const next=new Date(toDate+"T00:00:00.000Z");next.setUTCDate(next.getUTCDate()+1);query=query.lt("created_at",next.toISOString());}
      const orders:any[]=[];const pageSize=1000;let offset=0;
      while(offset<20000){const {data,error}=await query.order("created_at",{ascending:false}).range(offset,offset+pageSize-1);if(error)throw error;const batch=data||[];orders.push(...batch);if(batch.length<pageSize)break;offset+=pageSize;}
      const truncated=orders.length>=20000;
      const products=new Map<string,{name:string;sku:string;quantity:number;sales:number}>(),daily=new Map<string,{date:string;order_count:number;sales:number}>();
      let totalSales=0,totalSubtotal=0,totalDiscount=0;
      for(const order of orders){const amount=Math.max(0,Number(order.total_amount_krw)||0);totalSales+=amount;
        totalSubtotal+=Math.max(0,Number(order.subtotal_amount_krw)||0);
        totalDiscount+=Math.max(0,Number(order.discount_amount_krw)||0);
        const day=String(order.created_at||"").slice(0,10)||"날짜 미상";const dayRow=daily.get(day)||{date:day,order_count:0,sales:0};dayRow.order_count++;dayRow.sales+=amount;daily.set(day,dayRow);
        const items=Array.isArray(order.items)?order.items:[];for(const item of items){if(!item||typeof item!=="object")continue;
          const key=String(item.product_id||item.sku||item.name||item.product_name||"unknown"),quantity=Math.max(0,Math.min(100000,Math.floor(Number(item.quantity)||0)));
          const unitPrice=Math.max(0,Number(item.unit_price_krw??item.price_krw??item.unit_price)||0);
          const row=products.get(key)||{name:String(item.name||item.product_name||"상품 정보 없음"),sku:String(item.sku||"-"),quantity:0,sales:0};
          row.quantity+=quantity;row.sales+=unitPrice*quantity;products.set(key,row);
        }
      }
      // Supplier production costs are read from fulfillment jobs. Unknown costs stay
      // explicitly unregistered; they are never silently treated as zero.
      const orderIds=orders.map((order:any)=>order.id).filter(Boolean);
      const costsByOrder=new Map<string,{cost:number;jobs:number;missing:number}>();
      for(let start=0;start<orderIds.length;start+=500){
        const batchIds=orderIds.slice(start,start+500);
        const {data:jobs,error:jobsError}=await admin.from("moamoa_fulfillment_jobs")
          .select("order_id,quantity,supplier_unit_cost_krw").in("order_id",batchIds);
        if(jobsError)throw jobsError;
        for(const job of jobs||[]){
          const entry=costsByOrder.get(job.order_id)||{cost:0,jobs:0,missing:0};
          const qty=Math.max(0,Math.floor(Number(job.quantity)||0));
          const unit=Number(job.supplier_unit_cost_krw);
          entry.jobs++;
          if(Number.isFinite(unit)&&unit>0)entry.cost+=Math.round(unit)*qty;
          else entry.missing++;
          costsByOrder.set(job.order_id,entry);
        }
      }
      let supplierCostKnown=0,missingCostJobs=0,ordersWithoutJobs=0,ordersWithIncompleteCost=0;
      for(const order of orders){
        const entry=costsByOrder.get(order.id);
        if(!entry){ordersWithoutJobs++;continue;}
        supplierCostKnown+=entry.cost;missingCostJobs+=entry.missing;
        if(entry.missing>0)ordersWithIncompleteCost++;
      }
      const orderIdsForExpenses=orders.map((order:any)=>order.id).filter(Boolean);
      const expensesByOrder=new Map<string,any>();
      for(let start=0;start<orderIdsForExpenses.length;start+=500){
        const batchIds=orderIdsForExpenses.slice(start,start+500);
        const {data:expenseRows,error:expenseError}=await admin.from("moamoa_order_expenses")
          .select("order_id,shipping_cost_krw,payment_fee_krw,other_cost_krw,note,updated_at").in("order_id",batchIds);
        if(expenseError)throw expenseError;
        for(const expense of expenseRows||[])expensesByOrder.set(expense.order_id,expense);
      }
      let recordedShipping=0,recordedPaymentFees=0,recordedOtherCosts=0,ordersWithoutExpenses=0;
      const orderExpenseRows=orders.map((order:any)=>{
        const expense=expensesByOrder.get(order.id);
        if(!expense)ordersWithoutExpenses++;
        const shipping=Number(expense?.shipping_cost_krw)||0;
        const payment=Number(expense?.payment_fee_krw)||0;
        const other=Number(expense?.other_cost_krw)||0;
        recordedShipping+=shipping;recordedPaymentFees+=payment;recordedOtherCosts+=other;
        const supplier=costsByOrder.get(order.id);
        return {id:order.id,order_number:order.order_number,customer_name:order.customer_name,
          created_at:order.created_at,total_amount_krw:Number(order.total_amount_krw)||0,
          supplier_cost_known_krw:supplier?.cost||0,supplier_cost_missing_jobs:supplier?.missing||0,
          has_fulfillment_jobs:!!supplier,shipping_cost_krw:shipping,payment_fee_krw:payment,other_cost_krw:other,
          recorded_expense:!!expense,note:expense?.note||"",updated_at:expense?.updated_at||null};
      });
      const monthlyMap=new Map<string,any>();
      for(const row of orderExpenseRows){
        const month=String(row.created_at||"").slice(0,7)||"날짜 미상";
        const entry=monthlyMap.get(month)||{month,order_count:0,sales:0,supplier_cost_known:0,shipping_cost:0,payment_fees:0,other_costs:0,orders_without_expenses:0,missing_supplier_cost_jobs:0,orders_without_fulfillment:0};
        entry.order_count++;entry.sales+=row.total_amount_krw;entry.supplier_cost_known+=row.supplier_cost_known_krw;
        entry.shipping_cost+=row.shipping_cost_krw;entry.payment_fees+=row.payment_fee_krw;entry.other_costs+=row.other_cost_krw;
        if(!row.recorded_expense)entry.orders_without_expenses++;
        entry.missing_supplier_cost_jobs+=row.supplier_cost_missing_jobs;
        if(!row.has_fulfillment_jobs)entry.orders_without_fulfillment++;
        monthlyMap.set(month,entry);
      }
      const monthly=Array.from(monthlyMap.values()).sort((a,b)=>a.month.localeCompare(b.month)).map((entry:any)=>({
        ...entry,recorded_expenses:entry.shipping_cost+entry.payment_fees+entry.other_costs,
        provisional_remaining:entry.sales-entry.supplier_cost_known-entry.shipping_cost-entry.payment_fees-entry.other_costs
      }));
      const recordedExpenses=recordedShipping+recordedPaymentFees+recordedOtherCosts;
      const provisionalRemaining=totalSales-supplierCostKnown-recordedExpenses;
      await audit("매출 및 주문별 비용·잠정 수익성 통계 조회",null,{order_count:orders.length,from_date:fromDate||null,to_date:toDate||null,truncated,
        supplier_cost_known_krw:supplierCostKnown,recorded_expenses_krw:recordedExpenses,orders_without_expenses:ordersWithoutExpenses});
      return reply({total_sales:totalSales,total_subtotal:totalSubtotal,total_discount:totalDiscount,
        supplier_cost_known:supplierCostKnown,provisional_gross_profit:provisionalGrossProfit,
        provisional_gross_margin_pct:totalSales>0?Math.round(provisionalGrossProfit/totalSales*1000)/10:null,
        recorded_shipping_cost:recordedShipping,recorded_payment_fees:recordedPaymentFees,recorded_other_costs:recordedOtherCosts,
        recorded_expenses:recordedExpenses,provisional_remaining_after_recorded_costs:provisionalRemaining,
        provisional_remaining_margin_pct:totalSales>0?Math.round(provisionalRemaining/totalSales*1000)/10:null,
        orders_without_expenses:ordersWithoutExpenses,orders:orderExpenseRows.slice(0,500),order_detail_truncated:orderExpenseRows.length>500,monthly,
        missing_cost_jobs:missingCostJobs,orders_without_fulfillment:ordersWithoutJobs,orders_with_incomplete_cost:ordersWithIncompleteCost,
        order_count:orders.length,average_order:orders.length?Math.round(totalSales/orders.length):0,
        products:[...products.values()].sort((a,b)=>b.quantity-a.quantity).slice(0,100),daily:[...daily.values()].sort((a,b)=>a.date.localeCompare(b.date)),
        from_date:fromDate||null,to_date:toDate||null,truncated});
    }
    if (action === "list_member_orders") {
      const userId=String(body.user_id||"").trim();
      if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(userId))return reply({error:"올바른 회원 ID가 필요합니다."},400);
      const {data,error}=await admin.from("moamoa_orders").select("id,order_number,items,total_amount_krw,status,tracking_company,tracking_number,created_at,updated_at").eq("user_id",userId).order("created_at",{ascending:false}).limit(100);
      if(error)throw error;await audit("회원 구매 내역 조회",null,{user_id:userId,count:(data||[]).length});return reply({orders:data||[],limited:true});
    }
    if (action === "member_purchase_summary") {
      const userId=String(body.user_id||"").trim();
      if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(userId))return reply({error:"올바른 회원 ID가 필요합니다."},400);
      const orders:any[]=[]; const pageSize=1000; let offset=0;
      while(offset<20000){
        const {data,error}=await admin.from("moamoa_orders").select("total_amount_krw,status,created_at")
          .eq("user_id",userId).in("status",["paid","preparing","shipped","delivered"])
          .order("created_at",{ascending:false}).range(offset,offset+pageSize-1);
        if(error)throw error; const batch=data||[]; orders.push(...batch);
        if(batch.length<pageSize)break; offset+=pageSize;
      }
      const truncated=orders.length>=20000;
      const totalSpend=orders.reduce((sum,order)=>sum+Math.max(0,Number(order.total_amount_krw)||0),0);
      const tiers=[["일반",0],["실버",50000],["골드",150000],["VIP",300000]];
      let current=tiers[0]; for(const tier of tiers){if(totalSpend>=tier[1])current=tier;}
      const next=tiers.find(tier=>tier[1]>totalSpend)||null;
      await audit("회원 등급 및 구매 실적 조회",userId,{order_count:orders.length,total_spend:totalSpend,truncated});
      return reply({user_id:userId,tier:current[0],total_spend:totalSpend,order_count:orders.length,
        next_tier:next?next[0]:null,next_threshold:next?next[1]:null,
        remaining:next?Math.max(0,next[1]-totalSpend):0,truncated,
        tier_thresholds:{silver:50000,gold:150000,vip:300000}});
    }

    if (action === "purchase_segment_summary") {
      const orders:any[]=[];let offset=0;const pageSize=1000;
      while(offset<20000){
        const {data,error}=await admin.from("moamoa_orders")
          .select("user_id,total_amount_krw,status,created_at")
          .in("status",["paid","preparing","shipped","delivered"])
          .not("user_id","is","null").order("created_at",{ascending:true}).range(offset,offset+pageSize-1);
        if(error)throw error;
        const batch=data||[];orders.push(...batch);
        if(batch.length<pageSize)break;offset+=pageSize;
      }
      const customers=new Map<string,{orders:number;sales:number}>();
      for(const row of orders){
        const userId=String(row.user_id||"");if(!userId)continue;
        const item=customers.get(userId)||{orders:0,sales:0};
        item.orders++;item.sales+=Math.max(0,Number(row.total_amount_krw)||0);customers.set(userId,item);
      }
      const rows=[...customers.values()];
      const group=(predicate:(orders:number)=>boolean)=>rows.filter(item=>predicate(item.orders));
      const totals=(items:{orders:number;sales:number}[])=>({customers:items.length,sales_krw:items.reduce((sum,item)=>sum+item.sales,0)});
      const result={
        first_purchase:totals(group(count=>count===1)),
        repeat:totals(group(count=>count>=2&&count<=4)),
        loyal:totals(group(count=>count>=5&&count<=9)),
        vip:totals(group(count=>count>=10)),
        unique_buyers:rows.length,
        confirmed_orders:orders.length,
        truncated:orders.length>=20000,
        new_customer_count:null
      };
      await audit("구매 횟수별 쿠폰 대상 규모 조회",null,{unique_buyers:rows.length,confirmed_orders:orders.length,truncated:result.truncated});
      return reply(result);
    }
    if (action === "list_coupons") {
      const {data,error}=await admin.from("moamoa_coupons")
        .select("id,code,description,discount_type,discount_value,min_order_amount,max_discount_amount,usage_limit,usage_count,target_tier,target_purchase_segment,starts_at,ends_at,is_active,created_at,updated_at")
        .order("created_at",{ascending:false}).limit(500);
      if(error)throw error;
      const coupons=data||[];
      const ids=coupons.map((coupon:any)=>coupon.id);
      let reservedCounts=new Map<string,number>();
      if(ids.length){
        const {data:reservations,error:reservationError}=await admin.from("moamoa_coupon_redemptions")
          .select("coupon_id").in("coupon_id",ids).eq("status","reserved")
          .gt("reserved_until",new Date().toISOString()).limit(10000);
        if(reservationError)throw reservationError;
        for(const row of reservations||[])reservedCounts.set(row.coupon_id,(reservedCounts.get(row.coupon_id)||0)+1);
      }
      return reply({coupons:coupons.map((coupon:any)=>({...coupon,reserved_count:reservedCounts.get(coupon.id)||0}))});
    }
    if (action === "save_coupon") {
      const id=String(body.id||"").trim(), code=String(body.code||"").trim().toUpperCase();
      const description=String(body.description||"").trim(), type=String(body.discount_type||"");
      const value=Number(body.discount_value), minimum=Number(body.min_order_amount||0);
      const maximum=body.max_discount_amount===null||body.max_discount_amount===""?null:Number(body.max_discount_amount);
      const limit=body.usage_limit===null||body.usage_limit===""?null:Number(body.usage_limit);
      const targetTier=String(body.target_tier||"all");
      const targetPurchaseSegment=String(body.target_purchase_segment||"all");
      const starts=String(body.starts_at||"").trim()||new Date().toISOString(), ends=String(body.ends_at||"").trim()||null;
      const validDate=(v:string)=>!Number.isNaN(Date.parse(v));
      if(!/^[A-Z0-9][A-Z0-9_-]{2,39}$/.test(code)||description.length>500||!["all","일반","실버","골드","VIP"].includes(targetTier)||!["all","new_customer","first_purchase","repeat","loyal","vip"].includes(targetPurchaseSegment)||!["percent","fixed"].includes(type)||
        !Number.isSafeInteger(value)||value<1||(type==="percent"&&value>100)||!Number.isSafeInteger(minimum)||minimum<0||
        (maximum!==null&&(!Number.isSafeInteger(maximum)||maximum<0))||(limit!==null&&(!Number.isSafeInteger(limit)||limit<1))||
        !validDate(starts)||(ends!==null&&(!validDate(ends)||Date.parse(ends)<=Date.parse(starts))))
        return reply({error:"쿠폰 코드, 할인 값, 금액, 사용 한도 또는 운영 기간을 확인해 주세요."},400);
      const values={code,description,discount_type:type,discount_value:value,min_order_amount:minimum,
        max_discount_amount:maximum,usage_limit:limit,target_tier:targetTier,target_purchase_segment:targetPurchaseSegment,starts_at:new Date(starts).toISOString(),
        ends_at:ends?new Date(ends).toISOString():null,is_active:body.is_active===true,updated_at:new Date().toISOString()};
      const result=id?await admin.from("moamoa_coupons").update(values).eq("id",id).select("id,code").maybeSingle()
        :await admin.from("moamoa_coupons").insert(values).select("id,code").single();
      if(result.error)throw result.error; if(!result.data)return reply({error:"쿠폰을 찾을 수 없습니다."},404);
      await audit(id?"쿠폰 수정":"쿠폰 등록",null,{coupon_id:result.data.id,code}); return reply({saved:true,coupon:result.data});
    }
    if (action === "set_coupon_active") {
      const id=String(body.id||"").trim(); if(!id)return reply({error:"쿠폰 ID가 필요합니다."},400);
      const {data,error}=await admin.from("moamoa_coupons").update({is_active:body.is_active===true,updated_at:new Date().toISOString()}).eq("id",id).select("id,code,is_active").maybeSingle();
      if(error)throw error; if(!data)return reply({error:"쿠폰을 찾을 수 없습니다."},404);
      await audit(data.is_active?"쿠폰 활성화":"쿠폰 중지",null,{coupon_id:id,code:data.code}); return reply({saved:true,coupon:data});
    }
    if (action === "list_coupon_redemptions") {
      const couponId = String(body.coupon_id || "").trim();
      if (!/^[0-9a-f-]{36}$/i.test(couponId)) return reply({ error: "쿠폰 ID가 올바르지 않습니다." }, 400);
      const { data, error } = await admin.from("moamoa_coupon_redemptions")
        .select("id,coupon_id,user_id,order_id,coupon_code,discount_amount_krw,status,reserved_until,redeemed_at,created_at,moamoa_orders(order_number,customer_name,total_amount_krw,status,created_at)")
        .eq("coupon_id", couponId).order("created_at", { ascending: false }).limit(500);
      if (error) throw error;
      return reply({ redemptions: data || [] });
    }

    if (action === "get_site_design") {
      const {data,error}=await admin.from("moamoa_site_settings").select("settings").eq("setting_key","homepage").maybeSingle();
      if(error)throw error; return reply({settings:data?.settings||{}});
    }
    if (action === "save_site_design") {
      const settings=body.settings;
      if(!settings||typeof settings!=="object"||Array.isArray(settings)||JSON.stringify(settings).length>150000)
        return reply({error:"홈페이지 디자인 설정 형식이 올바르지 않습니다."},400);
      const hero=settings.hero||{},theme=settings.theme||{},sections=settings.sections||{};
      const color=(v)=>typeof v==="string"&&/^#[0-9a-fA-F]{6}$/.test(v);
      if(typeof hero.title!=="string"||hero.title.length>180||typeof hero.subtitle!=="string"||hero.subtitle.length>200||
        !color(theme.background)||!color(theme.accent)||!color(theme.text)||
        (hero.image_url&&!/^https:\/\//i.test(hero.image_url))||
        (hero.button_url&&!(/^(https:\/\/|[a-zA-Z0-9_./#?=&%-]{1,300}$)/i.test(hero.button_url))))
        return reply({error:"메인 문구, 링크 또는 색상 값을 확인해 주세요."},400);
      const allowed=["quick_links","intro","showcase","products","daily","promotions"];
      for(const key of allowed){const item=sections[key]||{};if(typeof item.visible!=="boolean"||!Number.isSafeInteger(Number(item.sort))||Number(item.sort)<0||Number(item.sort)>10000||(item.title!==undefined&&(typeof item.title!=="string"||item.title.length>100)))return reply({error:"홈페이지 영역 설정을 확인해 주세요."},400);}
      if(settings.gacha_ticket_packages!==undefined){
        const packages=settings.gacha_ticket_packages;
        const expected=[{id:"ticket_1",tickets:1},{id:"ticket_5",tickets:5},{id:"ticket_10",tickets:10}];
        if(!Array.isArray(packages)||packages.length!==3)
          return reply({error:"뽑기권 상품은 1장·5장·10장 세 종류로 설정해 주세요."},400);
        const normalized=packages.map((item:any)=>({
          id:String(item?.id||""),name:String(item?.name||"").trim(),
          tickets:Number(item?.tickets),price_krw:Number(item?.price_krw),active:item?.active===true
        }));
        if(expected.some(spec=>!normalized.some(item=>item.id===spec.id&&item.tickets===spec.tickets))||
          normalized.some(item=>!expected.some(spec=>spec.id===item.id&&spec.tickets===item.tickets)||
            !item.name||item.name.length>40||!Number.isSafeInteger(item.price_krw)||item.price_krw<100||item.price_krw>1000000)||
          !normalized.some(item=>item.active))
          return reply({error:"뽑기권 상품의 종류·가격·판매 상태를 확인해 주세요."},400);
        settings.gacha_ticket_packages=normalized;
      }
      if(settings.characters!==undefined){
        if(!Array.isArray(settings.characters)||settings.characters.length<1||settings.characters.length>300)
          return reply({error:"캐릭터는 1~300종 범위로 등록해 주세요."},400);
        const characterRows=settings.characters.map((item:any)=>({
          id:String(item?.id||"").trim(),name:String(item?.name||"").trim(),
          animal:String(item?.animal||"").trim(),rarity:String(item?.rarity||"일반").trim(),
          variety:String(item?.variety||item?.animal||"").trim()
        }));
        const ids=characterRows.map((item:any)=>item.id);
        if(characterRows.some((item:any)=>!/^[a-zA-Z0-9_-]{1,60}$/.test(item.id)||!item.name||item.name.length>40||
             !item.animal||item.animal.length>40||!["일반","희귀","에픽","전설"].includes(item.rarity)||item.variety.length>60)||
             new Set(ids).size!==ids.length)
          return reply({error:"캐릭터 이름, 동물 종류, 등급 또는 중복 식별자를 확인해 주세요."},400);
        settings.characters=characterRows;
      }
      const header=settings.header||{},footer=settings.footer||{},popup=settings.popup||{},pages=settings.pages||{};
      const pageKeys=["gacha","collection","character","shop","event","mypage","orders","auth","terms","privacy","payment-success"];
      for(const key of pageKeys){const item=pages[key]||{};if(["eyebrow","title","subtitle"].some(field=>item[field]!==undefined&&(typeof item[field]!=="string"||item[field].length>(field==="eyebrow"?80:field==="title"?100:180)))||(item.image_url!==undefined&&(typeof item.image_url!=="string"||item.image_url.length>2000||(item.image_url&&!/^https:\/\//i.test(item.image_url)))))return reply({error:"서브페이지 문구 또는 이미지 주소를 확인해 주세요."},400);}
      const menuLabels=header.menu_labels;
      if((header.logo_text!==undefined&&(typeof header.logo_text!=="string"||header.logo_text.length>40))||
        (header.tagline!==undefined&&(typeof header.tagline!=="string"||header.tagline.length>100))||
        (header.logo_image_url&&!/^https:\/\//i.test(header.logo_image_url))||
        (menuLabels!==undefined&&(!Array.isArray(menuLabels)||menuLabels.length!==5||menuLabels.some((x)=>typeof x!=="string"||x.length>40)))||
        Object.values(footer).some((x)=>typeof x!=="string"||x.length>160)||
        (popup.enabled!==undefined&&typeof popup.enabled!=="boolean")||
        (popup.title!==undefined&&(typeof popup.title!=="string"||popup.title.length>100))||
        (popup.body!==undefined&&(typeof popup.body!=="string"||popup.body.length>500))||
        (popup.image_url&&!/^https:\/\//i.test(popup.image_url))||
        (popup.button_url&&!(/^(https:\/\/|[a-zA-Z0-9_./#?=&%-]{1,300}$)/i.test(popup.button_url)))||
        (popup.button_label!==undefined&&(typeof popup.button_label!=="string"||popup.button_label.length>40)))
        return reply({error:"헤더, 푸터 또는 팝업 설정을 확인해 주세요."},400);
      if(Array.isArray(settings.characters)){
        const {error:catalogError}=await admin.rpc("sync_moamoa_character_catalog",{p_characters:settings.characters});
        if(catalogError)throw catalogError;
      }
      const {data,error}=await admin.from("moamoa_site_settings").upsert({setting_key:"homepage",settings,updated_at:new Date().toISOString(),updated_by:null},{onConflict:"setting_key"}).select("setting_key,updated_at").single();
      if(error)throw error;await audit("홈페이지 디자인 저장",null,{setting_key:"homepage",character_count:Array.isArray(settings.characters)?settings.characters.length:undefined});return reply({saved:true,updated_at:data.updated_at});
    }
    if (action === "list_promotions") {
      const {data,error}=await admin.from("moamoa_promotions").select("id,title,subtitle,description,image_url,cta_label,cta_url,starts_at,ends_at,is_active,sort_order,created_at,updated_at").order("sort_order",{ascending:true}).order("created_at",{ascending:false}).limit(500);
      if(error)throw error; return reply({promotions:data||[]});
    }
    if (action === "save_promotion") {
      const id=String(body.id||"").trim(), title=String(body.title||"").trim();
      const subtitle=String(body.subtitle||"").trim(), description=String(body.description||"").trim();
      const image=String(body.image_url||"").trim(), ctaLabel=String(body.cta_label||"").trim(), ctaUrl=String(body.cta_url||"").trim();
      const starts=String(body.starts_at||"").trim()||new Date().toISOString(), ends=String(body.ends_at||"").trim()||null;
      const sort=Number(body.sort_order||0), validDate=(v:string)=>!Number.isNaN(Date.parse(v));
      if(!title||title.length>120||subtitle.length>160||description.length>3000||ctaLabel.length>60||
        (image&&!/^https:\/\//i.test(image))||(ctaUrl&&!/^https:\/\//i.test(ctaUrl))||
        !validDate(starts)||(ends!==null&&(!validDate(ends)||Date.parse(ends)<=Date.parse(starts)))||
        !Number.isSafeInteger(sort)||sort<0||sort>100000)
        return reply({error:"프로모션 제목, 설명, 링크 또는 운영 기간을 확인해 주세요."},400);
      const values={title,subtitle,description,image_url:image,cta_label:ctaLabel,cta_url:ctaUrl,
        starts_at:new Date(starts).toISOString(),ends_at:ends?new Date(ends).toISOString():null,
        is_active:body.is_active===true,sort_order:sort,updated_at:new Date().toISOString()};
      const result=id?await admin.from("moamoa_promotions").update(values).eq("id",id).select("id,title").maybeSingle()
        :await admin.from("moamoa_promotions").insert(values).select("id,title").single();
      if(result.error)throw result.error; if(!result.data)return reply({error:"프로모션을 찾을 수 없습니다."},404);
      await audit(id?"프로모션 수정":"프로모션 등록",null,{promotion_id:result.data.id,title}); return reply({saved:true,promotion:result.data});
    }
    if (action === "set_promotion_active") {
      const id=String(body.id||"").trim(); if(!id)return reply({error:"프로모션 ID가 필요합니다."},400);
      const {data,error}=await admin.from("moamoa_promotions").update({is_active:body.is_active===true,updated_at:new Date().toISOString()}).eq("id",id).select("id,title,is_active").maybeSingle();
      if(error)throw error; if(!data)return reply({error:"프로모션을 찾을 수 없습니다."},404);
      await audit(data.is_active?"프로모션 활성화":"프로모션 중지",null,{promotion_id:id,title:data.title}); return reply({saved:true,promotion:data});
    }

    if (action === "list_product_history") {
      const productId=String(body.product_id||"").trim();
      if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(productId))return reply({error:"올바른 상품 ID가 필요합니다."},400);
      const {data,error}=await admin.from("member_activity_logs").select("id,email,action,details,created_at").contains("details",{product_id:productId}).order("created_at",{ascending:false}).limit(100);
      if(error)throw error;await audit("상품 변경 이력 조회",null,{product_id:productId,count:(data||[]).length});return reply({logs:data||[],limited:true});
    }
    if (action === "list_order_history") {
      const orderId = String(body.order_id || "").trim();
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(orderId)) {
        return reply({ error: "올바른 주문 ID가 필요합니다." }, 400);
      }
      const { data, error } = await admin.from("member_activity_logs")
        .select("id,email,action,details,created_at")
        .contains("details", { order_id: orderId })
        .order("created_at", { ascending: false })
        .limit(50);
      if (error) throw error;
      await audit("주문 처리 이력 조회", null, { order_id: orderId, count: (data || []).length });
      return reply({ logs: data || [], limited: true });
    }

    if (action === "update_order") {
      const id = String(body.id || "").trim();
      const nextStatus = String(body.status || "").trim();
      const trackingCompany = String(body.tracking_company || "").trim().slice(0, 80);
      const trackingNumber = String(body.tracking_number || "").trim().slice(0, 120);
      const adminNote = String(body.admin_note || "").trim().slice(0, 2000);
      const allowedNext = new Set(["preparing", "shipped", "delivered", "cancelled"]);
      if (!id || !allowedNext.has(nextStatus)) {
        return reply({ error: "주문 ID 또는 변경할 주문 상태가 올바르지 않습니다." }, 400);
      }
      const { data: current, error: currentError } = await admin.from("moamoa_orders")
        .select("id,order_number,status,payment_status").eq("id", id).maybeSingle();
      if (currentError) throw currentError;
      if (!current) return reply({ error: "주문을 찾을 수 없습니다." }, 404);
      const transitions: Record<string, string[]> = {
        pending_payment: ["cancelled"], paid: ["preparing"],
        preparing: ["shipped"], shipped: ["delivered"],
        delivered: [], cancelled: [], refunded: [],
      };
      if (!(transitions[current.status] || []).includes(nextStatus)) {
        return reply({ error: "허용되지 않는 주문 상태 변경입니다. 결제 확인 전에는 상품 준비를 시작할 수 없습니다." }, 409);
      }
      if (nextStatus === "shipped" && (!trackingCompany || !trackingNumber)) {
        return reply({ error: "배송 처리에는 택배사와 운송장 번호가 필요합니다." }, 400);
      }
      // Orders with supplier fulfillment jobs must be advanced from the
      // fulfillment workflow, so customer status follows actual supplier events.
      if (["preparing", "shipped", "delivered"].includes(nextStatus)) {
        const { count: fulfillmentCount, error: fulfillmentCheckError } = await admin
          .from("moamoa_fulfillment_jobs")
          .select("id", { count: "exact", head: true })
          .eq("order_id", id);
        if (fulfillmentCheckError) throw fulfillmentCheckError;
        if ((fulfillmentCount || 0) > 0) {
          return reply({
            error: "외부 제작업체 작업이 연결된 주문입니다. '제작·직배송' 탭에서 실제 업체 진행 상태와 운송장을 먼저 갱신해 주세요."
          }, 409);
        }
      }
      if (nextStatus === "cancelled") {
        const { data: cancelled, error: cancelError } = await admin.rpc("cancel_moamoa_order", { p_order_id: id, p_user_id: null });
        if (cancelError) throw cancelError;
        if (!cancelled?.cancelled) return reply({ error: "주문 취소 결과를 확인할 수 없습니다." }, 409);
        await audit("주문 상태 변경", null, { order_id: id, order_number: current.order_number,
          from: current.status, to: nextStatus, stock_restored: true });
        return reply({ updated: true, id, status: nextStatus, stock_restored: true });
      }
      const patch: Record<string, unknown> = {
        status: nextStatus, tracking_company: trackingCompany,
        tracking_number: trackingNumber, admin_note: adminNote,
        updated_at: new Date().toISOString(),
      };
      const { data: changed, error } = await admin.from("moamoa_orders").update(patch)
        .eq("id", id).eq("status", current.status).select("id").maybeSingle();
      if (error) throw error;
      if (!changed) return reply({ error: "주문 상태가 다른 관리자에 의해 먼저 변경됐습니다. 목록을 새로고침해 주세요." }, 409);
      await audit("주문 상태 변경", null, { order_id: id, order_number: current.order_number,
        from: current.status, to: nextStatus });
      return reply({ updated: true, id, status: nextStatus });
    }

    if (action === "set_admin_capabilities") {
      const email=String(body.email || "").trim().toLowerCase();
      const requested=body.capabilities;
      const validCapabilities=["members_read","members_edit","members_ban","members_delete","data_read","data_restore","announcements_manage","activity_logs_read","error_logs_read","security_logs_read","products_manage","orders_read","orders_manage","site_design_manage"];
      if (!email || !Array.isArray(requested) || requested.some((value: unknown)=>typeof value!=="string" || !validCapabilities.includes(value))) {
        return reply({error:"관리자 이메일 또는 권한 목록이 올바르지 않습니다."},400);
      }
      const {data,error}=await admin.from("admin_accounts")
        .update({capabilities:[...new Set(requested)],updated_at:new Date().toISOString()})
        .eq("email",email).eq("role","admin").select("email,capabilities").maybeSingle();
      if(error) throw error;
      if(!data) return reply({error:"일반 관리자 계정을 찾을 수 없습니다."},404);
      await audit("관리자 권한 변경",null,{target_email:email,capabilities:data.capabilities});
      return reply({saved:true,email,capabilities:data.capabilities});
    }

    if (action === "list_security_events") {
      const { data, error } = await admin.from("admin_security_events")
        .select("id,email,event_type,result,details,created_at")
        .order("created_at", { ascending: false }).limit(500);
      if (error) throw error;
      return reply({ events: data || [] });
    }

    if (action === "list_admin_accounts") {
      const { data, error } = await admin.from("admin_accounts")
        .select("email,role,is_active,capabilities,created_at,updated_at")
        .order("created_at", { ascending: true });
      if (error) throw error;
      return reply({ admins: data || [] });
    }

    if (action === "list_admin_activity_logs") {
      const days = Math.max(1, Math.min(365, Math.floor(Number(body.days) || 90)));
      const since = new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
      const logs: any[] = [];
      const pageSize = 1000;
      let offset = 0;
      while (offset < 5000) {
        const { data, error } = await admin.from("member_activity_logs")
          .select("id,email,action,details,created_at")
          .contains("details", { actor: "admin" })
          .gte("created_at", since)
          .order("created_at", { ascending: false })
          .range(offset, offset + pageSize - 1);
        if (error) throw error;
        const batch = data || [];
        logs.push(...batch);
        if (batch.length < pageSize) break;
        offset += pageSize;
      }
      await audit("관리자 활동 이력 조회", null, { days, count: logs.length, capped: logs.length >= 5000 });
      return reply({ logs, days, limited: logs.length >= 5000 });
    }

    if (action === "add_admin_account") {
      const email = String(body.email || "").trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        return reply({ error: "올바른 이메일 주소를 입력해 주세요." }, 400);
      }
      if (configuredSuperAdmins.includes(email)) {
        return reply({ error: "최고 관리자는 환경 보안 설정에서만 지정할 수 있습니다." }, 400);
      }
      const { error } = await admin.from("admin_accounts").upsert({
        email, role: "admin", is_active: true, updated_at: new Date().toISOString(),
      }, { onConflict: "email" });
      if (error) throw error;
      await audit("관리자 계정 등록", null, { target_email: email, role: "admin" });
      return reply({ saved: true, email });
    }

    if (action === "set_admin_active") {
      const email = String(body.email || "").trim().toLowerCase();
      const active = body.is_active === true;
      if (!email) return reply({ error: "관리자 이메일이 필요합니다." }, 400);
      if (configuredSuperAdmins.includes(email)) {
        return reply({ error: "최고 관리자 계정은 여기서 비활성화할 수 없습니다." }, 400);
      }
      if (email === normalizedEmail && !active) {
        return reply({ error: "현재 로그인한 관리자 계정은 비활성화할 수 없습니다." }, 400);
      }
      const { data, error } = await admin.from("admin_accounts")
        .update({ is_active: active, updated_at: new Date().toISOString() })
        .eq("email", email).eq("role", "admin").select("email").maybeSingle();
      if (error) throw error;
      if (!data) return reply({ error: "일반 관리자 계정을 찾을 수 없습니다." }, 404);
      await audit(active ? "관리자 계정 활성화" : "관리자 계정 비활성화", null, { target_email: email });
      return reply({ saved: true, email, is_active: active });
    }

    if (action === "list_announcements") {
      const { data, error } = await admin.from("announcements")
        .select("id,title,body,is_published,created_at,updated_at,published_at,announcement_type,character_id,image_url,publish_at,show_teaser,new_until")
        .order("created_at", { ascending: false }).limit(200);
      if (error) throw error;
      return reply({ announcements: data || [] });
    }

    if (action === "save_announcement") {
      const id = String(body.id || "");
      const title = String(body.title || "").trim();
      const content = String(body.body || "").trim();
      const isPublished = body.is_published === true;
      const announcementType = String(body.announcement_type || "notice");
      const characterId = String(body.character_id || "").trim();
      const imageUrl = String(body.image_url || "").trim();
      const publishAtRaw = String(body.publish_at || "").trim();
      const newUntilRaw = String(body.new_until || "").trim();
      const publishAt = publishAtRaw ? new Date(publishAtRaw) : null;
      const newUntil = newUntilRaw ? new Date(newUntilRaw) : null;
      const showTeaser = body.show_teaser === true;
      const now = Date.now();
      if (!title || title.length > 120 || !content || content.length > 10000 ||
          !["notice","character_news"].includes(announcementType) ||
          (characterId && !/^[a-zA-Z0-9_-]{1,60}$/.test(characterId)) ||
          (imageUrl && (!/^https:\/\//i.test(imageUrl) || imageUrl.length > 2000)) ||
          (publishAtRaw && Number.isNaN(publishAt.getTime())) ||
          (newUntilRaw && Number.isNaN(newUntil.getTime())) ||
          (showTeaser && (!isPublished || announcementType !== "character_news" || !publishAt || publishAt.getTime() <= now)) ||
          (newUntil && newUntil.getTime() <= (publishAt ? publishAt.getTime() : now))) {
        return reply({ error: "제목·내용·공개 일정·NEW 기간 또는 미리보기 설정을 확인해 주세요." }, 400);
      }
      const values = {
        title, body: content, is_published: isPublished,
        announcement_type: announcementType, character_id: characterId || null, image_url: imageUrl || null,
        publish_at: publishAt ? publishAt.toISOString() : null,
        show_teaser: showTeaser && isPublished && announcementType === "character_news",
        new_until: newUntil ? newUntil.toISOString() : null,
        updated_at: new Date().toISOString(),
        published_at: isPublished ? new Date().toISOString() : null,
      };
      const result = id
        ? await admin.from("announcements").update(values).eq("id", id).select("id").single()
        : await admin.from("announcements").insert(values).select("id").single();
      if (result.error) throw result.error;
      await audit(id ? "소식 수정" : "소식 등록", null, { announcement_id: result.data.id, title, announcement_type: announcementType });
      return reply({ saved: true, id: result.data.id });
    }

    if (action === "delete_announcement") {
      const id = String(body.id || "");
      if (!id) return reply({ error: "공지사항 ID가 필요합니다." }, 400);
      const { error } = await admin.from("announcements").delete().eq("id", id);
      if (error) throw error;
      await audit("공지사항 삭제", null, { announcement_id: id });
      return reply({ deleted: true });
    }

    if (action === "list_activity_logs") {
      const analytics = body.analytics === true;
      const days = Math.max(1, Math.min(365, Number(body.days) || 30));
      if (!analytics && body.extended !== true) {
        const { data, error } = await admin.from("member_activity_logs")
          .select("id,user_id,email,action,details,created_at")
          .order("created_at", { ascending: false }).limit(200);
        if (error) throw error;
        return reply({ logs: data || [], limited: true });
      }
      if (!analytics && body.extended === true) {
        const extendedDays = Math.max(1, Math.min(365, Math.floor(Number(body.days) || 90)));
        const since = new Date(Date.now() - extendedDays * 24 * 60 * 60 * 1000).toISOString();
        const logs: any[] = [];
        const pageSize = 1000;
        let offset = 0;
        while (offset < 5000) {
          const { data, error } = await admin.from("member_activity_logs")
            .select("id,user_id,email,action,details,created_at")
            .gte("created_at", since)
            .order("created_at", { ascending: false })
            .range(offset, offset + pageSize - 1);
          if (error) throw error;
          const batch = data || [];
          logs.push(...batch);
          if (batch.length < pageSize) break;
          offset += pageSize;
        }
        await audit("회원 활동 이력 조회", null, { days: extendedDays, count: logs.length, capped: logs.length >= 5000 });
        return reply({ logs, days: extendedDays, limited: logs.length >= 5000 });
      }
      const since = new Date(Date.now() - days * 24 * 60 * 60 * 1000).toISOString();
      const logs: any[] = [];
      let offset = 0;
      const pageSize = 1000;
      while (offset < 10000) {
        const { data, error } = await admin.from("member_activity_logs")
          .select("id,user_id,email,action,details,created_at")
          .gte("created_at", since)
          .order("created_at", { ascending: false })
          .range(offset, offset + pageSize - 1);
        if (error) throw error;
        const batch = data || [];
        logs.push(...batch);
        if (batch.length < pageSize) break;
        offset += pageSize;
      }
      await audit("운영 분석 조회", null, { days, count: logs.length, capped: logs.length >= 10000 });
      return reply({ logs, limited: logs.length >= 10000, days });
    }

    if (action === "list_member_activity_logs") {
      const userId = String(body.user_id || "").trim();
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(userId)) {
        return reply({ error: "올바른 회원 ID가 필요합니다." }, 400);
      }
      const { data, error } = await admin.from("member_activity_logs")
        .select("id,user_id,email,action,details,created_at")
        .eq("user_id", userId)
        .order("created_at", { ascending: false })
        .limit(100);
      if (error) throw error;
      return reply({ logs: data || [], user_id: userId, limited: true });
    }

    if (action === "report_error") {
      const message = String(body.message || "").trim();
      const source = String(body.source || "manager").slice(0, 120);
      if (!message) return reply({ error: "오류 내용이 필요합니다." }, 400);
      const { error } = await admin.from("admin_error_logs").insert({
        source, message: message.slice(0, 1500),
        details: { actor_email: actorEmail, ...(body.details && typeof body.details === "object" ? body.details : {}) },
      });
      if (error) throw error;
      return reply({ logged: true });
    }

    if (action === "list_error_logs") {
      const { data, error } = await admin.from("admin_error_logs")
        .select("id,source,message,details,created_at")
        .order("created_at", { ascending: false }).limit(200);
      if (error) throw error;
      return reply({ logs: data || [] });
    }

    if (action === "grant_gacha_tickets") {
      const userIds = Array.isArray(body.user_ids) ? [...new Set(body.user_ids)] : [];
      const amount = Number(body.amount);
      const reason = String(body.reason || "").trim().slice(0, 300);
      const requestId = String(body.request_id || "");
      if (!userIds.length || userIds.length > 100 ||
          userIds.some((id: unknown) => typeof id !== "string" || !/^[0-9a-f-]{36}$/i.test(id)) ||
          !Number.isInteger(amount) || amount < 1 || amount > 10000 ||
          reason.length < 2 || !/^[0-9a-f-]{36}$/i.test(requestId)) {
        return reply({ error: "회원 선택, 지급 수량(1~10,000장), 사유를 확인해 주세요." }, 400);
      }
      const results = [];
      for (const userId of userIds as string[]) {
        const { data: target, error: targetError } = await admin.auth.admin.getUserById(userId);
        if (targetError || !target?.user?.id) {
          results.push({ user_id: userId, ok: false, error: "회원을 찾을 수 없습니다." });
          continue;
        }
        const { data, error } = await admin.rpc("admin_grant_gacha_tickets", {
          p_user_id: userId, p_amount: amount, p_reason: reason,
          p_actor_email: actorEmail, p_request_id: requestId,
        });
        if (error) {
          console.error("Admin gacha ticket grant failed:", error.message);
          results.push({ user_id: userId, ok: false, error: "지급 처리에 실패했습니다." });
          continue;
        }
        await audit("뽑기권 무상 지급", userId, {
          amount, reason, balance: Number(data?.balance || 0),
          already_granted: data?.already_granted === true,
        });
        results.push({ user_id: userId, ok: true, granted: Number(data?.granted || amount),
          balance: Number(data?.balance || 0), already_granted: data?.already_granted === true });
      }
      const succeeded = results.filter((item) => item.ok).length;
      return reply({ ok: succeeded === results.length, succeeded, failed: results.length-succeeded, results });
    }

    if (action === "list") {
      const page = Math.max(1, Math.min(1000, Number(body.page) || 1));
      const perPage = Math.max(1, Math.min(100, Number(body.perPage) || 100));
      const { data, error } = await admin.auth.admin.listUsers({ page, perPage });
      if (error) throw error;
      const users = (data.users || []).map((u) => ({
        id: u.id, email: u.email || "", created_at: u.created_at || "",
        last_sign_in_at: u.last_sign_in_at || "",
        email_confirmed_at: u.email_confirmed_at || "",
        banned_until: u.banned_until || "",
        user_metadata: {
          full_name: u.user_metadata?.full_name || "",
          nickname: u.user_metadata?.nickname || "",
          phone: u.user_metadata?.phone || "",
          address: u.user_metadata?.address || "",
        },
      }));
      await audit("회원 목록 조회", null, { count: users.length });
      return reply({ users, page, perPage, total: data.total ?? null });
    }

    if (action === "search") {
      const query = String(body.query || "").trim().toLowerCase();
      if (!query || query.length > 120) return reply({ error: "검색어는 1~120자로 입력해 주세요." }, 400);
      const requestedPage = Math.max(1, Math.min(1000, Number(body.page) || 1));
      const perPage = Math.max(1, Math.min(100, Number(body.perPage) || 100));
      const matches: any[] = [];
      let page = 1;
      let searchLimited = false;
      while (page <= 1000) {
        const { data, error } = await admin.auth.admin.listUsers({ page, perPage: 1000 });
        if (error) throw error;
        const batch = data.users || [];
        for (const u of batch) {
          const metadata = u.user_metadata || {};
          const haystack = [
            u.email || "", metadata.full_name || "", metadata.nickname || "",
            metadata.phone || "", metadata.address || "", u.id || "",
          ].join(" ").toLowerCase();
          if (haystack.includes(query)) {
            matches.push({
              id: u.id, email: u.email || "", created_at: u.created_at || "",
              last_sign_in_at: u.last_sign_in_at || "",
              email_confirmed_at: u.email_confirmed_at || "",
              banned_until: u.banned_until || "",
              user_metadata: {
                full_name: metadata.full_name || "", nickname: metadata.nickname || "",
                phone: metadata.phone || "", address: metadata.address || "",
              },
            });
          }
        }
        if (batch.length < 1000 || (data.total != null && page * 1000 >= data.total)) break;
        page += 1;
      }
      if (page > 1000) searchLimited = true;
      const total = matches.length;
      const start = (requestedPage - 1) * perPage;
      await audit("회원 전체 검색", null, { query, matched: total, scanned_pages: page });
      return reply({
        users: matches.slice(start, start + perPage),
        page: requestedPage, perPage, total, search_limited: searchLimited,
      });
    }

    if (action === "batch_member_action") {
      const userIds = body.user_ids;
      const operation = String(body.operation || "");
      const duration = String(body.duration || "24h");
      const allowedDurations = ["24h", "168h", "720h", "876000h"];
      if (!Array.isArray(userIds) || userIds.length < 1 || userIds.length > 100 ||
          userIds.some((id) => typeof id !== "string" || !id)) {
        return reply({ error: "일괄 작업은 회원 1~100명을 선택해야 합니다." }, 400);
      }
      if (!["ban", "unban"].includes(operation)) return reply({ error: "지원하지 않는 일괄 작업입니다." }, 400);
      if (operation === "ban" && !allowedDurations.includes(duration)) {
        return reply({ error: "허용되지 않은 차단 기간입니다." }, 400);
      }
      if (userIds.includes(user.id)) return reply({ error: "현재 로그인한 관리자 계정은 일괄 작업 대상에 포함할 수 없습니다." }, 400);
      const uniqueIds = [...new Set(userIds)];
      const succeeded: string[] = [];
      const failed: { user_id: string; error: string }[] = [];
      // Process in small concurrent batches to keep the request within the client timeout.
      for (let index = 0; index < uniqueIds.length; index += 10) {
        const chunk = uniqueIds.slice(index, index + 10);
        const results = await Promise.all(chunk.map(async (userId) => {
          const { data, error } = await admin.auth.admin.updateUserById(userId,
            { ban_duration: operation === "ban" ? duration : "none" });
          return { userId, data, error };
        }));
        for (const result of results) {
          if (result.error || !result.data.user) {
            failed.push({ user_id: result.userId, error: result.error?.message || "회원을 찾을 수 없습니다." });
          } else {
            succeeded.push(result.userId);
          }
        }
      }
      await audit(operation === "ban" ? "회원 일괄 차단" : "회원 일괄 차단 해제",
        null, { requested: uniqueIds.length, succeeded: succeeded.length, failed: failed.length, duration: operation === "ban" ? duration : null });
      return reply({ succeeded: succeeded.length, succeeded_user_ids: succeeded, failed });
    }

    if (action === "update_profile") {
      const userId = String(body.user_id || "");
      if (!userId) return reply({ error: "회원 ID가 필요합니다." }, 400);
      const { data: existing, error: getError } = await admin.auth.admin.getUserById(userId);
      if (getError || !existing.user) return reply({ error: "회원을 찾을 수 없습니다." }, 404);
      const allowed = ["full_name", "nickname", "phone", "address"];
      const patch: Record<string, string> = {};
      for (const key of allowed) patch[key] = String(body.profile?.[key] ?? "").trim();
      if (!patch.full_name || !patch.nickname) return reply({ error: "이름과 닉네임은 필수입니다." }, 400);
      const { data, error } = await admin.auth.admin.updateUserById(userId, {
        user_metadata: { ...(existing.user.user_metadata || {}), ...patch },
      });
      if (error) throw error;
      await audit("회원 정보 수정", userId, { fields: Object.keys(patch) });
      return reply({ updated: true, user_id: data.user.id });
    }

    if (action === "ban_user") {
      const userId = String(body.user_id || "");
      const duration = String(body.duration || "");
      const allowedDurations = ["24h", "168h", "720h", "876000h"];
      if (!userId) return reply({ error: "회원 ID가 필요합니다." }, 400);
      if (userId === user.id) return reply({ error: "현재 로그인한 관리자 계정은 차단할 수 없습니다." }, 400);
      if (!allowedDurations.includes(duration)) return reply({ error: "허용되지 않은 차단 기간입니다." }, 400);
      const { data, error } = await admin.auth.admin.updateUserById(userId, { ban_duration: duration });
      if (error) throw error;
      await audit("회원 차단", userId, { duration });
      return reply({ banned: true, user_id: data.user.id, banned_until: data.user.banned_until || "" });
    }

    if (action === "unban_user") {
      const userId = String(body.user_id || "");
      if (!userId) return reply({ error: "회원 ID가 필요합니다." }, 400);
      if (userId === user.id) return reply({ error: "현재 로그인한 관리자 계정은 차단 해제 대상이 아닙니다." }, 400);
      const { data, error } = await admin.auth.admin.updateUserById(userId, { ban_duration: "none" });
      if (error) throw error;
      await audit("회원 차단 해제", userId);
      return reply({ unbanned: true, user_id: data.user.id });
    }

    if (action === "list_gacha_draws") {
      const page = Math.max(1, Math.floor(Number(body.page) || 1));
      const perPage = Math.min(1000, Math.max(1, Math.floor(Number(body.perPage) || 1000)));
      const start = (page - 1) * perPage;
      const end = start + perPage - 1;
      const { data, error, count } = await admin.from("moamoa_gacha_draws")
        .select("user_id,character_id,is_legacy,drawn_at", { count: "exact" })
        .order("drawn_at", { ascending: false }).range(start, end);
      if (error) throw error;
      return reply({ draws: data || [], page, perPage, total: count ?? null });
    }

    if (action === "list_attendance") {
      const page = Math.max(1, Math.floor(Number(body.page) || 1));
      const perPage = Math.min(1000, Math.max(1, Math.floor(Number(body.perPage) || 1000)));
      const start = (page - 1) * perPage;
      const end = start + perPage - 1;
      const { data, error, count } = await admin.from("moamoa_attendance")
        .select("user_id,attendance_date,checked_at", { count: "exact" })
        .order("attendance_date", { ascending: false }).range(start, end);
      if (error) throw error;
      return reply({ attendance: data || [], page, perPage, total: count ?? null });
    }

    if (action === "list_data") {
      const page = Math.max(1, Math.floor(Number(body.page) || 1));
      const perPage = Math.min(500, Math.max(1, Math.floor(Number(body.perPage) || 500)));
      const start = (page - 1) * perPage;
      const end = start + perPage - 1;
      const { data, error, count } = await admin.from("user_data")
        .select("user_id,payload,updated_at", { count: "exact" })
        .order("updated_at", { ascending: false })
        .range(start, end);
      if (error) throw error;
      await audit("회원 데이터 조회", null, { count: (data || []).length, page, total: count ?? null });
      return reply({ records: data || [], page, perPage, total: count ?? null });
    }

    if (action === "restore_data") {
      const records = body.records;
      if (!Array.isArray(records) || records.length < 1 || records.length > 500) {
        return reply({ error: "복구 데이터는 1~500건이어야 합니다." }, 400);
      }
      if (JSON.stringify(records).length > 5_000_000) {
        return reply({ error: "백업 파일 크기가 너무 큽니다. 5MB 이하로 나눠 복구해 주세요." }, 413);
      }
      const rows: { user_id: string; payload: Record<string, unknown>; updated_at?: string }[] = [];
      for (const item of records) {
        if (!item || typeof item.user_id !== "string" || !item.user_id ||
            typeof item.payload !== "object" || item.payload === null || Array.isArray(item.payload)) {
          return reply({ error: "백업 데이터의 회원 ID 또는 payload 형식이 올바르지 않습니다." }, 400);
        }
        rows.push({ user_id: item.user_id, payload: item.payload });
      }
      const { error } = await admin.from("user_data").upsert(rows, { onConflict: "user_id" });
      if (error) throw error;
      await audit("회원 데이터 복구", null, { count: rows.length });
      return reply({ restored: rows.length });
    }

    if (action === "delete_user") {
      const userId = String(body.user_id || "");
      if (!userId) return reply({ error: "회원 ID가 필요합니다." }, 400);
      if (userId === user.id) return reply({ error: "현재 로그인한 관리자 계정은 이 화면에서 삭제할 수 없습니다." }, 400);
      if (body.confirmation !== "DELETE_MEMBER") return reply({ error: "삭제 확인값이 올바르지 않습니다." }, 400);
      const { error } = await admin.auth.admin.deleteUser(userId);
      if (error) throw error;
      await audit("회원 계정 삭제", null, { deleted_user_id: userId });
      return reply({ deleted: true, user_id: userId });
    }

    return reply({ error: "지원하지 않는 요청입니다." }, 400);
  } catch (error) {
    const errorRecord = error && typeof error === "object"
      ? error as Record<string, unknown>
      : {};
    const message = error instanceof Error
      ? error.message
      : typeof errorRecord.message === "string"
        ? errorRecord.message
        : typeof error === "string"
          ? error
          : JSON.stringify(error) || String(error);
    const errorCode = typeof errorRecord.code === "string" ? errorRecord.code : "";
    const errorDetails = typeof errorRecord.details === "string" ? errorRecord.details : "";
    const errorHint = typeof errorRecord.hint === "string" ? errorRecord.hint : "";
    console.error("MOAMOA admin API error:", JSON.stringify({
      action: currentAction, code: errorCode, message, details: errorDetails, hint: errorHint,
    }));
    if (adminClient) {
      const { error: logError } = await adminClient.from("admin_error_logs").insert({
        source: "admin-users:" + currentAction,
        message: message.slice(0, 1500),
        details: {
          action: currentAction, actor_email: actorEmail,
          ...(errorCode ? { error_code: errorCode } : {}),
          ...(errorDetails ? { error_details: errorDetails.slice(0, 1000) } : {}),
          ...(errorHint ? { error_hint: errorHint.slice(0, 500) } : {}),
        },
      });
      if (logError) console.error("MOAMOA error log write failed:", logError.message);
    }
    return reply({ error: "관리자 요청을 처리하지 못했습니다. 서버 로그를 확인해 주세요." }, 500);
  }
});
