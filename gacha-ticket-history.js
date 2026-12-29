(function(){
 const root=document.getElementById("ticketHistoryList"),status=document.getElementById("ticketHistoryStatus");
 if(!root||!status)return;
 let loadSequence=0;
 const labels={purchase:"뽑기권 충전",draw:"캐릭터 뽑기",admin_adjustment:"관리자 무상 지급",refund:"뽑기권 환불"};
 const money=value=>"₩ "+Number(value||0).toLocaleString("ko-KR");
 const escape=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 function render(entries){
  if(!entries.length){root.innerHTML="";status.textContent="아직 뽑기권 이용 내역이 없어요.";return;}
  root.innerHTML=entries.map(item=>{
   const meta=item.metadata||{},type=labels[item.transaction_type]||"뽑기권 변동",delta=Number(item.delta||0);
   const date=item.created_at?new Date(item.created_at).toLocaleString("ko-KR",{dateStyle:"medium",timeStyle:"short"}):"";
   let detail="";
   if(item.transaction_type==="purchase")detail=(meta.package_name||"뽑기권 상품")+" · "+money(meta.amount_krw);
   else if(item.transaction_type==="draw")detail="캐릭터 ID "+(meta.character_id||item.reference_id||"");
   else if(item.transaction_type==="admin_adjustment")detail=meta.reason||"관리자 지급";
   else if(item.transaction_type==="refund")detail="환불 처리";
   return '<li class="ticket-history-item"><span class="ticket-history-symbol">'+(delta>0?"+":"−")+'</span><div class="ticket-history-copy"><b>'+escape(type)+'</b><small>'+escape(detail)+'</small><time>'+escape(date)+'</time></div><strong class="'+(delta>0?"is-plus":"is-minus")+'">'+(delta>0?"+":"")+delta.toLocaleString("ko-KR")+'장</strong></li>';
  }).join("");
  status.textContent="최근 "+entries.length+"건의 뽑기권 변동 내역입니다.";
 }
 async function load(){
  const sequence=++loadSequence,cloud=window.MOAMOA_CLOUD;
  if(!cloud?.user||!cloud.ready){root.replaceChildren();status.textContent="로그인 후 내역을 확인할 수 있어요.";return;}
  status.textContent="뽑기권 내역을 불러오고 있어요.";
  try{
   const entries=await cloud.getMyGachaTicketHistory(30);
   if(sequence!==loadSequence||!window.MOAMOA_CLOUD?.user)return;
   render(entries);
  }catch(error){
   if(sequence!==loadSequence)return;
   root.replaceChildren();status.textContent=error.message||"내역을 불러오지 못했어요.";
  }
 }
 document.addEventListener("moamoa:auth-session",load);
 document.addEventListener("moamoa:cloud-ready",load);
 document.addEventListener("moamoa:signed-out",load);
 document.addEventListener("moamoa:ticket-balance-updated",load);
 load();
})();