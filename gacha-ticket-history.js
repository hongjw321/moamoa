(function(){
 const root=document.getElementById("ticketHistoryList"),status=document.getElementById("ticketHistoryStatus");
 if(!root||!status)return;
 let loadSequence=0;
 const labels={purchase:"뽑기권 충전",draw:"캐릭터 뽑기",admin_adjustment:"관리자 무상 지급",refund:"뽑기권 환불"};
 const money=value=>"₩ "+Number(value||0).toLocaleString("ko-KR");
 const escape=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 function characterName(id,metadata){
  if(metadata?.character_name)return String(metadata.character_name);
  if(!id)return "캐릭터 정보 없음";
  const catalogue=window.MOAMOA_CHARACTER_CATALOG;
  if(typeof catalogue==="function"){
   const match=catalogue().find(person=>person.id===id);
   if(match?.name)return match.name;
  }
  return "캐릭터 정보 없음";
 }
 function render(entries){
  if(!entries.length){root.innerHTML="";status.textContent="아직 뽑기권 이용 내역이 없어요.";return;}
  root.innerHTML=entries.map(item=>{
   const meta=item.metadata||{},type=labels[item.transaction_type]||"뽑기권 변동",delta=Number(item.delta||0);
   const date=item.created_at?new Date(item.created_at).toLocaleString("ko-KR",{dateStyle:"medium",timeStyle:"short"}):"";
   let detail="";
   if(item.transaction_type==="purchase"){
    const count=Number(meta.ticket_count||delta);
    detail=(meta.package_name||"뽑기권 상품")+" · "+count.toLocaleString("ko-KR")+"장 · "+money(meta.amount_krw);
   }else if(item.transaction_type==="draw"){
    detail=characterName(meta.character_id||item.reference_id,meta)+" 뽑기";
   }else if(item.transaction_type==="admin_adjustment")detail=meta.reason||"관리자 지급";
   else if(item.transaction_type==="refund")detail=(meta.package_name||"뽑기권 환불")+(meta.amount_krw?" · "+money(meta.amount_krw):"");
   return '<li class="ticket-history-item"><span class="ticket-history-symbol">'+(delta>0?"+":"−")+'</span><div class="ticket-history-copy"><b>'+escape(type)+'</b><small>'+escape(detail)+'</small><time>'+escape(date)+'</time></div><strong class="'+(delta>0?"is-plus":"is-minus")+'">'+(delta>0?"+":"")+delta.toLocaleString("ko-KR")+'장</strong></li>';
  }).join("");
  status.textContent="최근 "+entries.length+"건의 뽑기권 변동 내역입니다.";
 }
 async function load(){
  const sequence=++loadSequence,cloud=window.MOAMOA_CLOUD,userId=cloud?.user?.id;
  if(!userId||!cloud.ready){root.replaceChildren();status.textContent="로그인 후 내역을 확인할 수 있어요.";return;}
  status.textContent="뽑기권 내역을 불러오고 있어요.";
  try{
   const entries=await cloud.getMyGachaTicketHistory(30);
   if(sequence!==loadSequence||window.MOAMOA_CLOUD?.user?.id!==userId)return;
   render(entries);
  }catch(error){
   if(sequence!==loadSequence||window.MOAMOA_CLOUD?.user?.id!==userId)return;
   root.replaceChildren();status.textContent=error.message||"내역을 불러오지 못했어요.";
  }
 }
 document.addEventListener("moamoa:auth-session",load);
 document.addEventListener("moamoa:cloud-ready",load);
 document.addEventListener("moamoa:signed-out",load);
 document.addEventListener("moamoa:ticket-balance-updated",load);
 load();
})();