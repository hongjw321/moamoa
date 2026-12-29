(async function(){
 const status=document.getElementById("ticketPaymentResult");
 const orderLabel=document.getElementById("ticketPaymentOrder");
 const params=new URLSearchParams(location.search);
 const paymentKey=params.get("paymentKey")||"";
 const orderId=params.get("orderId")||"";
 const amount=Number(params.get("amount"));
 if(!paymentKey||!/^MOAT-[0-9a-f-]{36}$/i.test(orderId)||!Number.isSafeInteger(amount)||amount<100){
  status.textContent="결제 승인 정보가 올바르지 않습니다. 가챠 페이지에서 잔액을 확인해 주세요.";
  return;
 }
 try{
  const started=Date.now();
  let cloud=window.MOAMOA_CLOUD;
  while((!cloud?.authReady||!cloud?.ready)&&Date.now()-started<15000){
   await new Promise(resolve=>setTimeout(resolve,200));cloud=window.MOAMOA_CLOUD;
  }
  if(!cloud?.user||!cloud.ready)throw new Error("로그인 세션을 확인할 수 없어요. 다시 로그인한 뒤 잔액을 확인해 주세요.");
  const result=await cloud.confirmGachaTicketPayment({paymentKey,orderId,amount});
  if(!result?.confirmed)throw new Error("결제 승인 결과를 확인하지 못했어요.");
  status.textContent="결제가 확인되어 뽑기권 "+Number(result.ticket_count||0)+"장이 계정에 충전됐어요.";
  orderLabel.textContent="주문번호: "+(result.order_number||orderId)+" · 남은 뽑기권 "+Number(result.remaining_tickets||0)+"장";
 }catch(error){
  status.textContent=error?.message||"충전 결과를 확인하지 못했어요. 주문번호를 보관해 주세요.";
  orderLabel.textContent="주문번호: "+orderId;
 }
})();