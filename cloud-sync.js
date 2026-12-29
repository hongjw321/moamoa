(function(){
  const cfg=window.MOAMOA_SUPABASE_CONFIG||{};
  const configured=cfg.url&&cfg.anonKey&&!cfg.url.includes("YOUR_")&&!cfg.anonKey.includes("YOUR_");
  window.MOAMOA_CLOUD={configured,user:null,client:null,ready:false,authReady:false,hasSession:false};
  const accountStatus=document.getElementById("accountStatus");
  if(!configured||!window.supabase){
    if(configured)document.dispatchEvent(new CustomEvent("moamoa:character-catalog-error",{detail:{message:"Supabase 클라이언트를 불러오지 못했습니다."}}));
    if(accountStatus)accountStatus.textContent="현재는 이 브라우저에만 저장 중이에요. Supabase 연결 후 계정 동기화를 사용할 수 있어요.";
    console.info("MOAMOA cloud sync is waiting for Supabase project settings.");return;
  }
  const client=window.supabase.createClient(cfg.url,cfg.anonKey);
  window.MOAMOA_CLOUD.client=client;
  // The server filters scheduled character releases before the client renders the catalogue.
  client.rpc("get_available_character_catalog").then(({data,error})=>{
    if(error){console.warn("MOAMOA character release catalogue unavailable:",error.message);document.dispatchEvent(new CustomEvent("moamoa:character-catalog-error",{detail:{message:error.message}}));return;}
    const characterIds=(Array.isArray(data)?data:[]).map(row=>row.character_id).filter(id=>typeof id==="string");
    document.dispatchEvent(new CustomEvent("moamoa:character-catalog-ready",{detail:{characterIds}}));
  }).catch(error=>{console.warn("MOAMOA character release catalogue failed:",error);document.dispatchEvent(new CustomEvent("moamoa:character-catalog-error",{detail:{message:String(error?.message||error)}}));});
  // Public catalogue is readable only for active products under the products table RLS policy.
  client.from("moamoa_products")
    .select("id,sku,name,description,price_krw,stock_quantity,fulfillment_mode,image_url,category,gallery_urls,option_groups")
    .eq("is_active",true).order("updated_at",{ascending:false}).limit(100)
    .then(({data,error})=>{
      if(error){console.warn("MOAMOA public catalogue unavailable:",error.message);document.dispatchEvent(new CustomEvent("moamoa:products-error",{detail:{message:error.message}}));return;}
      if(Array.isArray(data))
        document.dispatchEvent(new CustomEvent("moamoa:products-ready",{detail:{products:data}}));
    }).catch(error=>{console.warn("MOAMOA public catalogue load failed:",error);document.dispatchEvent(new CustomEvent("moamoa:products-error",{detail:{message:String(error?.message||error)}}));});
  // Public homepage design settings contain presentation-only content.
  client.from("moamoa_site_settings").select("settings").eq("setting_key","homepage").maybeSingle()
    .then(({data,error})=>{
      if(error){console.warn("MOAMOA homepage design unavailable:",error.message);document.dispatchEvent(new CustomEvent("moamoa:site-design-ready",{detail:{settings:{}}}));return;}
      document.dispatchEvent(new CustomEvent("moamoa:site-design-ready",{detail:{settings:data?.settings&&typeof data.settings==="object"?data.settings:{}}}));
    }).catch(error=>{console.warn("MOAMOA homepage design load failed:",error);document.dispatchEvent(new CustomEvent("moamoa:site-design-ready",{detail:{settings:{}}}));});
  // Public promotions are protected by a narrow RLS policy and contain no private data.
  client.from("moamoa_promotions")
    .select("id,title,subtitle,description,image_url,cta_label,cta_url,starts_at,ends_at,sort_order")
    .eq("is_active",true).lte("starts_at",new Date().toISOString())
    .or("ends_at.is.null,ends_at.gt."+new Date().toISOString())
    .order("sort_order",{ascending:true}).order("created_at",{ascending:false}).limit(12)
    .then(({data,error})=>{
      if(error){console.warn("MOAMOA public promotions unavailable:",error.message);return;}
      const now=Date.now();
      const promotions=(Array.isArray(data)?data:[]).filter(item=>!item.ends_at||Date.parse(item.ends_at)>now);
      document.dispatchEvent(new CustomEvent("moamoa:promotions-ready",{detail:{promotions}}));
    }).catch(error=>console.warn("MOAMOA public promotions load failed:",error));
  let saving=false,saveQueued=false,mergeInProgress=false,authGeneration=0,loadingUserId=null;
  const storageKey="moamoa_demo_v2";
  const ownerKey="moamoa_cloud_owner";
  const emptyPayload=()=>({used:false,owned:[],history:[],attendance:[],cart:[]});
  function normalizePayload(value){
    const source=value&&typeof value==="object"&&!Array.isArray(value)?value:{};
    const validCharacterId=x=>typeof x==="string"&&/^[a-zA-Z0-9_-]{1,60}$/.test(x);
    const validProducts=["case","keyring","grip","sticker"];
    return {
      used:!!source.used,
      owned:[...new Set((Array.isArray(source.owned)?source.owned:[]).filter(validCharacterId))],
      history:(Array.isArray(source.history)?source.history:[]).filter(x=>x&&typeof x==="object").slice(-500).map(x=>({id:String(x.id||"").slice(0,40),name:String(x.name||"친구").slice(0,40),date:String(x.date||"").slice(0,40)})),
      attendance:[...new Set((Array.isArray(source.attendance)?source.attendance:[]).filter(x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)))].slice(-366),
      cart:(Array.isArray(source.cart)?source.cart:[]).filter(x=>x&&typeof x.id==="string"&&(validProducts.includes(x.id)||/^[0-9a-f-]{36}$/i.test(x.id))).map(x=>({id:x.id,qty:Math.max(1,Math.min(99,Math.floor(Number(x.qty)||1))),options:Object.fromEntries(Object.entries(x.options&&typeof x.options==="object"&&!Array.isArray(x.options)?x.options:{}).filter(([k,v])=>typeof k==="string"&&typeof v==="string"&&k.length<=30&&v.length<=40).slice(0,8))}))
    };
  }
  const readLocal=()=>{try{return normalizePayload(JSON.parse(localStorage.getItem(storageKey))||emptyPayload())}catch{return emptyPayload()}};
  function mergeData(local,remote){
    const a=normalizePayload(local),b=normalizePayload(remote);
    const history=[...b.history,...a.history];
    const seen=new Set();
    const mergedHistory=history.filter(x=>{const k=[x.id,x.date,x.name].join("|");if(seen.has(k))return false;seen.add(k);return true;});
    const cartMap=new Map();
    [...(b.cart||[]),...(a.cart||[])].forEach(x=>{const options=x.options||{},key=x.id+"|"+JSON.stringify(options),old=cartMap.get(key);cartMap.set(key,{id:x.id,qty:Math.max(Number(old&&old.qty)||0,Number(x.qty)||0),options});});
    return normalizePayload({used:a.used||b.used,owned:[...b.owned,...a.owned],history:mergedHistory,attendance:[...b.attendance,...a.attendance],cart:[...cartMap.values()]});
  }
  async function saveCloud(){
    if(!window.MOAMOA_CLOUD.user||saving)return;
    saving=true;saveQueued=false;
    try{
      const payload=readLocal();
      const {error}=await client.from("user_data").upsert({user_id:window.MOAMOA_CLOUD.user.id,payload,updated_at:new Date().toISOString()},{onConflict:"user_id"});
      if(error)throw error;
      document.dispatchEvent(new CustomEvent("moamoa:cloud-saved"));
    }catch(error){console.error("MOAMOA cloud save failed:",error);document.dispatchEvent(new CustomEvent("moamoa:cloud-error",{detail:error.message}));}
    finally{saving=false;if(saveQueued){saveQueued=false;setTimeout(saveCloud,300);}}
  }
  function queueSave(){if(!window.MOAMOA_CLOUD.user)return;saveQueued=true;setTimeout(()=>{if(!saving)saveCloud();},500);}
  async function loadUser(user){
    if(!user||!user.id)return;
    // INITIAL_SESSION and getSession can report the same account almost simultaneously.
    // TOKEN_REFRESHED also fires routinely; do not reload an already-ready account.
    if(window.MOAMOA_CLOUD.ready&&window.MOAMOA_CLOUD.user?.id===user.id)return;
    if(loadingUserId===user.id)return;
    const generation=++authGeneration;
    loadingUserId=user.id;
    // Do not allow writes until this account's remote data has been loaded successfully.
    window.MOAMOA_CLOUD.user=null;
    window.MOAMOA_CLOUD.ready=false;
    if(accountStatus)accountStatus.textContent="계정 연결됨 · 컬렉션과 기록을 동기화하고 있어요.";
    mergeInProgress=true;
    try{
      const previousOwner=localStorage.getItem(ownerKey);
      const {data:row,error}=await client.from("user_data").select("payload").eq("user_id",user.id).maybeSingle();
      if(error)throw error;
      if(generation!==authGeneration)return;
      // Never import an unowned browser cache into an account: it may belong to a different person on a shared device.
      const local=previousOwner===user.id?readLocal():null;
      const merged=mergeData(local,row&&row.payload);
      if(generation!==authGeneration)return;
      localStorage.setItem(storageKey,JSON.stringify(merged));
      localStorage.setItem(ownerKey,user.id);
      window.MOAMOA_CLOUD.user=user;
      if(typeof refresh==="function")refresh();
      if(typeof renderAttendance==="function")renderAttendance();
      window.MOAMOA_CLOUD.ready=true;
      if(accountStatus)accountStatus.textContent="클라우드 동기화 연결됨 · 다른 기기에서도 이어서 사용할 수 있어요.";
      document.dispatchEvent(new CustomEvent("moamoa:cloud-ready",{detail:{user}}));
      await saveCloud();
    }catch(error){
      if(generation!==authGeneration)return;
      window.MOAMOA_CLOUD.user=null;
      window.MOAMOA_CLOUD.ready=false;
      if(accountStatus)accountStatus.textContent="클라우드 데이터를 불러오지 못했어요. 다른 계정 데이터가 저장되지 않도록 동기화를 일시 중지했어요.";
      console.error("MOAMOA cloud load failed:",error);
      document.dispatchEvent(new CustomEvent("moamoa:cloud-error",{detail:error.message}));
    } finally{
      // An older account load must not clear the lock belonging to a newer login.
      if(generation===authGeneration){
        mergeInProgress=false;
        loadingUserId=null;
      }
    }
  }
  if(typeof persist==="function"){
    const originalPersist=persist;
    persist=function(){originalPersist();if(!mergeInProgress)queueSave();};
  }
  async function drawFreeCharacter(animal="전체"){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("계정 동기화가 완료된 뒤 다시 시도해 주세요.");
    const {data,error}=animal&&animal!=="전체"
      ?await client.rpc("draw_free_character_for_animal",{p_animal:animal})
      :await client.rpc("draw_free_character");
    if(error)throw error;
    return data||{};
  }
  async function getMyGachaTicketHistory(limit=20){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인과 계정 동기화가 완료되어야 뽑기권 내역을 확인할 수 있어요.");
    const data=await invokeGachaTicketOrders({action:"get_history",limit});
    return Array.isArray(data.entries)?data.entries:[];
  }
  async function getMyGachaTicketBalance(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인과 계정 동기화가 완료되어야 뽑기권을 확인할 수 있어요.");
    const data=await invokeGachaTicketOrders({action:"get_balance"});
    return Number(data.balance||0);
  }
  async function drawPaidCharacters(animal="전체",drawCount=1){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인과 계정 동기화가 완료되어야 유료 뽑기를 이용할 수 있어요.");
    const count=Number(drawCount);
    if(![1,10].includes(count))throw new Error("1회 또는 10회 뽑기만 이용할 수 있어요.");
    const requestKey="moamoa_paid_draw_pending_request_"+count;
    let requestId="";
    try{requestId=sessionStorage.getItem(requestKey)||"";}catch{}
    if(!requestId){
      requestId=crypto.randomUUID();
      try{sessionStorage.setItem(requestKey,requestId);}catch{}
    }
    const data=await invokeGachaTicketOrders({
      action:"draw_characters",
      animal:animal&&animal!=="전체"?animal:null,
      draw_count:count,
      request_id:requestId
    });
    try{sessionStorage.removeItem(requestKey);}catch{}
    document.dispatchEvent(new CustomEvent("moamoa:ticket-balance-updated",{detail:{balance:Number(data?.remaining_tickets||0)}}));
    return data||{};
  }
  async function drawPaidCharacter(animal="전체"){
    const data=await drawPaidCharacters(animal,1);
    return {...data,character_id:data.characters?.[0]?.character_id||null};
  }
  async function invokeGachaTicketOrders(body){
    const {data,error}=await client.functions.invoke("gacha-ticket-orders",{body});
    if(error){
      let message=error.message||"뽑기권 요청을 처리하지 못했어요.";
      try{
        const payload=await error.context?.json?.();
        if(payload?.error)message=payload.error;
      }catch{}
      throw new Error(message);
    }
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function getGachaTicketPackages(){
    return invokeGachaTicketOrders({action:"get_packages"});
  }
  async function createGachaTicketOrder(packageId,idempotencyKey){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인 후 뽑기권을 구매할 수 있어요.");
    return invokeGachaTicketOrders({action:"create_order",package_id:packageId,idempotency_key:idempotencyKey});
  }
  async function getGachaTicketPaymentConfig(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인 후 결제를 진행할 수 있어요.");
    return invokeGachaTicketOrders({action:"get_payment_config"});
  }
  async function confirmGachaTicketPayment(payload){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인 세션을 확인할 수 없어요.");
    return invokeGachaTicketOrders({action:"confirm_payment",...payload});
  }
  async function claimDailyAttendance(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("계정 동기화가 완료된 뒤 다시 시도해 주세요.");
    const {data,error}=await client.rpc("claim_daily_attendance");
    if(error)throw error;
    return data||{};
  }
  window.MOAMOA_CLOUD.drawFreeCharacter=drawFreeCharacter;
  window.MOAMOA_CLOUD.getMyGachaTicketBalance=getMyGachaTicketBalance;
  window.MOAMOA_CLOUD.getMyGachaTicketHistory=getMyGachaTicketHistory;
  window.MOAMOA_CLOUD.drawPaidCharacter=drawPaidCharacter;
  window.MOAMOA_CLOUD.drawPaidCharacters=drawPaidCharacters;
  window.MOAMOA_CLOUD.getGachaTicketPackages=getGachaTicketPackages;
  window.MOAMOA_CLOUD.createGachaTicketOrder=createGachaTicketOrder;
  window.MOAMOA_CLOUD.getGachaTicketPaymentConfig=getGachaTicketPaymentConfig;
  window.MOAMOA_CLOUD.confirmGachaTicketPayment=confirmGachaTicketPayment;
  window.MOAMOA_CLOUD.claimDailyAttendance=claimDailyAttendance;
  client.auth.onAuthStateChange((event,session)=>{
    if(event==="PASSWORD_RECOVERY"){window.MOAMOA_CLOUD.passwordRecovery=true;document.dispatchEvent(new CustomEvent("moamoa:password-recovery"));}
    window.MOAMOA_CLOUD.authReady=true;
    window.MOAMOA_CLOUD.hasSession=!!(session&&session.user);
    // Authentication state is independent of profile-data synchronization.
    // Publish the session immediately so the homepage never mistakes a signed-in
    // member for a guest while user_data is still loading (or temporarily unavailable).
    document.dispatchEvent(new CustomEvent("moamoa:auth-session",{detail:{user:session?.user||null}}));
    if(session&&session.user){setTimeout(()=>loadUser(session.user),0);}
    else{
      authGeneration++;
      loadingUserId=null;
      const hadUser=!!window.MOAMOA_CLOUD.user;
      const hadOwnedCache=!!localStorage.getItem(ownerKey);
      window.MOAMOA_CLOUD.user=null;
      window.MOAMOA_CLOUD.ready=false;
      if(event==="SIGNED_OUT"&&(hadUser||hadOwnedCache)){
        // Clear account-owned browser data even if sign-out happened while the
        // initial cloud load was still pending and user was not yet assigned.
        localStorage.removeItem(storageKey);
        localStorage.removeItem(ownerKey);
        if(typeof refresh==="function")refresh();
        if(typeof renderAttendance==="function")renderAttendance();
      }
      if(accountStatus)accountStatus.textContent="로그인하면 컬렉션과 출석 기록을 계정에 보관할 수 있어요.";
      document.dispatchEvent(new CustomEvent("moamoa:signed-out"));
    }
  });
  client.auth.getSession().then(({data,error})=>{
    if(error)console.error(error);
    window.MOAMOA_CLOUD.authReady=true;
    window.MOAMOA_CLOUD.hasSession=!!(data.session&&data.session.user);
    document.dispatchEvent(new CustomEvent("moamoa:auth-session",{detail:{user:data.session?.user||null}}));
    if(data.session&&data.session.user&&window.MOAMOA_CLOUD.user?.id!==data.session.user.id)loadUser(data.session.user);
  }).catch(error=>{console.error(error);window.MOAMOA_CLOUD.authReady=true;});
  async function createStoreOrder(payload){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("주문하려면 로그인과 계정 동기화가 완료되어야 합니다.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"create_order",...payload}});
    if(error)throw new Error(data?.error||error.message||"주문 요청에 실패했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function getMyTierSummary(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인이 필요합니다.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"get_my_tier_summary"}});
    if(error)throw new Error(data?.error||error.message||"회원 등급을 불러오지 못했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function validateStoreCoupon(code,subtotal){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("쿠폰을 적용하려면 로그인해 주세요.");
    const {data,error}=await client.functions.invoke("storefront-orders",{
      body:{action:"validate_coupon",code:String(code||""),subtotal_amount_krw:Number(subtotal)}
    });
    if(error)throw new Error(data?.error||error.message||"쿠폰 확인에 실패했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function getTossPaymentConfig(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인이 필요합니다.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"get_payment_config"}});
    if(error)throw new Error(data?.error||error.message||"결제 설정을 불러오지 못했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function confirmTossPayment(payload){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인이 필요합니다.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"confirm_payment",...payload}});
    if(error)throw new Error(data?.error||error.message||"결제 승인 확인에 실패했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  async function listMyOrders(){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("주문 내역을 보려면 로그인해 주세요.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"list_my_orders"}});
    if(error)throw new Error(data?.error||error.message||"주문 내역을 불러오지 못했습니다.");
    if(data?.error)throw new Error(data.error);
    return Array.isArray(data?.orders)?data.orders:[];
  }
  async function cancelMyOrder(orderId){
    if(!window.MOAMOA_CLOUD.user||!window.MOAMOA_CLOUD.ready)
      throw new Error("로그인이 필요합니다.");
    const {data,error}=await client.functions.invoke("storefront-orders",{body:{action:"cancel_my_order",order_id:orderId}});
    if(error)throw new Error(data?.error||error.message||"주문을 취소하지 못했습니다.");
    if(data?.error)throw new Error(data.error);
    return data||{};
  }
  window.MOAMOA_CLOUD.createStoreOrder=createStoreOrder;
  window.MOAMOA_CLOUD.getTossPaymentConfig=getTossPaymentConfig;
  window.MOAMOA_CLOUD.getMyTierSummary=getMyTierSummary;
  window.MOAMOA_CLOUD.validateStoreCoupon=validateStoreCoupon;
  window.MOAMOA_CLOUD.confirmTossPayment=confirmTossPayment;
  window.MOAMOA_CLOUD.listMyOrders=listMyOrders;
  window.MOAMOA_CLOUD.cancelMyOrder=cancelMyOrder;
  window.MOAMOA_CLOUD.signOut=()=>client.auth.signOut();
})();
