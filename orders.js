(function(){
 const statusLabels={pending_payment:"결제 대기",paid:"결제 완료",preparing:"외부 제작업체 제작 중",shipped:"배송 중",delivered:"배송 완료",cancelled:"취소/예약 만료",refunded:"환불"};
 const paymentLabels={unverified:"결제 확인 전",pending:"결제 진행 중",processing:"결제 승인 확인 중",paid:"결제 완료",failed:"결제 실패",cancelled:"결제 취소",refunded:"환불"};
 const money=value=>"₩ "+Number(value||0).toLocaleString("ko-KR");
 const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const status=document.getElementById("ordersStatus"),list=document.getElementById("ordersList");
 async function load(){
  const cloud=window.MOAMOA_CLOUD;
  if(!cloud?.user||!cloud?.ready){
   status.textContent=cloud?.authReady?"주문 내역은 로그인한 회원만 확인할 수 있어요.":"계정 연결을 기다리고 있어요.";
   list.innerHTML=cloud?.authReady?'<p class="empty-state"><a href="auth.html?next=orders.html">로그인하기</a></p>':"";
   return;
  }
  status.textContent="주문 내역을 불러오고 있어요.";
  try{
   const orders=await cloud.listMyOrders();
   status.textContent="총 "+orders.length+"건의 주문이 있어요.";
   list.innerHTML=orders.length?orders.map(order=>{
    const items=Array.isArray(order.items)?order.items:[];
    const expiry=order.reservation_expires_at?new Date(order.reservation_expires_at):null;
    const reservation=order.status==="pending_payment"&&order.payment_status!=="processing"&&expiry
      ?'<p class="order-expiry">결제 가능 기한: '+esc(expiry.toLocaleString("ko-KR"))+'</p><button class="btn outline order-cancel" data-cancel-order="'+esc(order.id)+'" type="button">주문 취소</button>':"";
    const tracking=order.tracking_number?'<div class="order-tracking"><p>배송 정보: '+esc(order.tracking_company)+' '+esc(order.tracking_number)+'</p><a href="https://search.naver.com/search.naver?query='+encodeURIComponent((order.tracking_company||"택배")+" "+order.tracking_number)+'" target="_blank" rel="noopener noreferrer">배송 조회 ↗</a></div>':"";
    const discount=Number(order.discount_amount_krw||0);
    const couponLine=discount>0?'<div class="order-discount"><span>쿠폰 '+esc(order.coupon_code||"할인")+'</span><b>−'+money(discount)+'</b></div>':"";
    const subtotalLine=discount>0?'<div class="order-subtotal"><span>상품 합계</span><b>'+money(order.subtotal_amount_krw)+'</b></div>':"";
    const progressStages=[["paid","결제"],["preparing","준비"],["shipped","배송"],["delivered","완료"]];
    const progressIndex=progressStages.findIndex(stage=>stage[0]===order.status);
    const progress=progressIndex>=0?'<ol class="order-progress" aria-label="주문 진행 단계">'+progressStages.map((stage,index)=>'<li class="'+(index<=progressIndex?'is-done ':'')+(index===progressIndex?'is-current':'')+'">'+stage[1]+'</li>').join("")+'</ol>':"";
    return '<article class="order-card"><div class="order-card-head"><b>'+esc(order.order_number)+'</b><span class="order-status">'+esc(order.payment_status==="processing"?"결제 승인 확인 중":(statusLabels[order.status]||order.status))+'</span></div><small>'+esc(new Date(order.created_at).toLocaleString("ko-KR"))+'</small>'+progress+'<div class="order-items">'+items.map(item=>'<div><span>'+esc(item.name)+' × '+esc(item.quantity)+'</span><b>'+money(item.line_total_krw)+'</b></div>').join("")+'</div>'+subtotalLine+couponLine+'<div class="order-card-total"><span>결제 금액</span><b>'+money(order.total_amount_krw)+'</b></div><p class="order-payment">결제 상태: '+esc(paymentLabels[order.payment_status]||order.payment_status)+'</p>'+reservation+tracking+'</article>';
   }).join(""):'<div class="empty-state">아직 주문 내역이 없어요. <a href="shop.html">모아모아 샵 둘러보기</a></div>';
  }catch(error){status.textContent=error.message||"주문 내역을 불러오지 못했어요.";list.innerHTML="";}
 }
 document.addEventListener("moamoa:cloud-ready",load);
 document.addEventListener("moamoa:signed-out",load);
 list.addEventListener("click",async event=>{
  const button=event.target.closest("[data-cancel-order]");if(!button)return;
  if(!confirm("미결제 주문을 취소할까요? 결제 전 주문만 취소할 수 있습니다."))return;
  button.disabled=true;button.textContent="취소 처리 중...";
  try{await window.MOAMOA_CLOUD.cancelMyOrder(button.dataset.cancelOrder);await load();}
  catch(error){status.textContent=error.message||"주문 취소에 실패했어요.";button.disabled=false;button.textContent="주문 취소";}
 });
 document.getElementById("ordersRefresh")?.addEventListener("click",load);
 window.addEventListener("load",()=>setTimeout(load,0));
})();