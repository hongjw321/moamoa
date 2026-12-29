(function(){
 const root=document.getElementById("ticketPackages");
 const status=document.getElementById("ticketPackageStatus");
 if(!root||!status)return;
 const money=value=>"₩ "+Number(value||0).toLocaleString("ko-KR");
 const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 function currentCloud(){return window.MOAMOA_CLOUD||{};}
 let checkoutInProgress=false;
 function updateAuthCopy(){
  const cloud=currentCloud();
  root.querySelectorAll("[data-ticket-buy]").forEach(button=>{
   if(!checkoutInProgress)button.textContent=cloud.user?"구매하기":"로그인 후 구매";
   button.disabled=checkoutInProgress;
  });
 }
 function render(packages){
  const active=(Array.isArray(packages)?packages:[]).filter(item=>item.active===true);
  if(!active.length){status.textContent="현재 판매 중인 뽑기권 상품이 없습니다.";root.innerHTML="";return;}
  root.innerHTML=active.map(item=>{
   const count=Number(item.tickets),price=Number(item.price_krw);
   const featured=count===10;
   const unit=Math.round(price/count);
   return '<article class="ticket-package-card'+(featured?' is-featured':'')+'">'+
    (featured?'<span class="ticket-package-unit">BEST VALUE</span>':'<span class="ticket-package-unit">MOAMOA TICKET</span>')+
    '<b class="ticket-package-quantity">'+count+'장</b>'+
    '<strong>'+esc(item.name)+'</strong>'+
    '<b class="ticket-package-price">'+money(price)+'</b>'+
    '<small class="ticket-package-unit">장당 '+money(unit)+'</small>'+
    '<button class="btn pink full" type="button" data-ticket-buy="'+esc(item.id)+'">구매하기</button>'+
    '</article>';
  }).join("");
  status.textContent="원하는 수량을 선택해 구매할 수 있어요. 결제 완료가 확인되면 계정 잔액에 자동 충전됩니다.";
  updateAuthCopy();
 }
 async function load(){
  status.textContent="판매 상품을 불러오고 있어요.";
  try{
   const cloud=currentCloud();
   if(typeof cloud.getGachaTicketPackages!=="function")throw new Error("결제 서비스를 준비하고 있어요. 잠시 후 새로고침해 주세요.");
   const result=await cloud.getGachaTicketPackages();
   render(result.packages||[]);
  }catch(error){
   status.textContent=error.message||"뽑기권 상품을 불러오지 못했어요.";
   root.innerHTML="";
  }
 }
 async function buy(packageId,button){
  const cloud=currentCloud();
  if(!cloud.user||!cloud.ready){
   location.href="auth.html?next=gacha.html%23ticket-charge";
   return;
  }
  if(checkoutInProgress)return;
  checkoutInProgress=true;
  root.querySelectorAll("[data-ticket-buy]").forEach(item=>{item.disabled=true;item.textContent=item===button?"주문 생성 중...":"결제 진행 중";});
  try{
   const orderResult=await cloud.createGachaTicketOrder(packageId,crypto.randomUUID());
   const order=orderResult.order;
   if(!order?.order_number)throw new Error("주문 정보를 생성하지 못했어요.");
   const config=await cloud.getGachaTicketPaymentConfig();
   if(!config.configured||!config.client_key)throw new Error(config.error||"토스페이먼츠 테스트 결제 설정을 확인해 주세요.");
   if(typeof window.TossPayments!=="function")throw new Error("결제 모듈을 불러오지 못했어요. 새로고침 후 다시 시도해 주세요.");
   const toss=window.TossPayments(config.client_key);
   const payment=toss.payment({customerKey:cloud.user.id});
   const customerName=cloud.user.user_metadata?.full_name||cloud.user.user_metadata?.name||String(cloud.user.email||"").split("@")[0]||"모아모아 회원";
   await payment.requestPayment({
    method:"CARD",
    amount:{currency:"KRW",value:Number(order.total_amount_krw)},
    orderId:order.order_number,
    orderName:order.package_name,
    successUrl:new URL("gacha-ticket-payment-result.html",location.href).href,
    failUrl:new URL("gacha-ticket-payment-fail.html",location.href).href,
    customerEmail:cloud.user.email,
    customerName:String(customerName).slice(0,40)
   });
  }catch(error){
   if(error?.code==="USER_CANCEL")status.textContent="결제가 취소됐어요. 원할 때 다시 구매할 수 있습니다.";
   else status.textContent=error?.message||"주문 또는 결제를 시작하지 못했어요.";
   checkoutInProgress=false;
   root.querySelectorAll("[data-ticket-buy]").forEach(item=>{item.disabled=false;item.textContent=item===button?"다시 구매하기":(currentCloud().user?"구매하기":"로그인 후 구매");});
  }
 }
 root.addEventListener("click",event=>{
  const button=event.target.closest("[data-ticket-buy]");
  if(!button)return;
  buy(button.dataset.ticketBuy,button);
 });
 document.addEventListener("moamoa:auth-session",updateAuthCopy);
 document.addEventListener("moamoa:cloud-ready",updateAuthCopy);
 document.addEventListener("moamoa:signed-out",updateAuthCopy);
 load();
})();