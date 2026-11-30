(async()=>{
 const result=document.getElementById("paymentResult"),orderLabel=document.getElementById("paymentOrder");
 const params=new URLSearchParams(location.search);
 const paymentKey=params.get("paymentKey")||"",orderId=params.get("orderId")||"",amount=Number(params.get("amount"));
 if(!paymentKey||!orderId||!Number.isSafeInteger(amount)||amount<=0){
  result.textContent="결제 승인 정보가 올바르지 않습니다. 주문 내역에서 상태를 확인해 주세요.";return;
 }
 try{
  const cloud=window.MOAMOA_CLOUD;
  const started=Date.now();
  while((!cloud?.authReady||!cloud?.ready)&&Date.now()-started<12000)
   await new Promise(resolve=>setTimeout(resolve,200));
  if(!cloud?.user||!cloud?.ready)throw new Error("로그인 세션을 확인할 수 없습니다. 다시 로그인한 뒤 주문 내역을 확인해 주세요.");
  const confirmation=await cloud.confirmTossPayment({paymentKey,orderId,amount});
  if(!confirmation?.confirmed)throw new Error("결제 승인 결과를 확인하지 못했습니다.");
  result.textContent=confirmation.already_confirmed?"이미 확인된 결제입니다.":"테스트 결제가 정상 승인되었어요. 실제 금액은 청구되지 않았습니다.";
  orderLabel.textContent="주문번호: "+(confirmation.order_number||orderId);
 }catch(error){
  result.textContent=error?.message||"결제 결과를 확인하지 못했습니다. 주문 내역을 확인해 주세요.";
  orderLabel.textContent="주문번호: "+orderId;
 }
})();