(function(){
 const $=id=>document.getElementById(id);
 let mode="login";
 const notice=$("cloudNotice"),form=$("authForm"),submit=$("authSubmit"),message=$("authMessage");
 function showMessage(text,isError=false){message.textContent=text;message.className="auth-message "+(isError?"error":"");}
 function client(){return window.MOAMOA_CLOUD&&window.MOAMOA_CLOUD.client;}
 function setMode(next){mode=next;const recovery=mode==="recovery";if(recovery){$("authForms").hidden=false;$("signedInPanel").hidden=true;}document.querySelector(".auth-tabs").hidden=recovery;$("emailField").hidden=recovery;$("email").required=!recovery;$("passwordConfirmField").hidden=!recovery;$("passwordConfirm").required=recovery;document.querySelectorAll(".auth-tab").forEach(b=>b.classList.toggle("active",b.dataset.mode===mode));$("password").autocomplete=mode==="login"?"current-password":"new-password";$("password").minLength=mode==="signup"||recovery?8:1;$("password").placeholder=mode==="login"?"비밀번호를 입력해 주세요":"8자 이상 · 영문과 숫자 조합";$("passwordHint").hidden=mode!=="signup"&&!recovery;submit.textContent=recovery?"새 비밀번호 저장":mode==="login"?"로그인":"회원가입";$("resetPassword").hidden=mode!=="login";$("resendConfirmation").hidden=recovery;$("signupFields").hidden=mode!=="signup";["fullName","nickname","phone","address","signupConsent"].forEach(id=>{const el=$(id);el.required=mode==="signup"&&(id==="fullName"||id==="nickname"||id==="signupConsent");});showMessage(recovery?"새 비밀번호를 입력해 주세요.":"");}
 document.querySelectorAll(".auth-tab").forEach(b=>b.addEventListener("click",()=>setMode(b.dataset.mode)));
 setMode("login");
 $("password").addEventListener("input",()=>{const hint=$("passwordHint");if(!hint)return;const value=$("password").value;const ok=/(?=.*[A-Za-z])(?=.*\d).{8,}/.test(value);hint.textContent=ok?"비밀번호 조건을 충족했어요.":"영문과 숫자를 포함해 8자 이상 입력해 주세요.";hint.classList.toggle("auth-success",ok);});
 if(!window.MOAMOA_CLOUD||!window.MOAMOA_CLOUD.configured){notice.textContent="아직 클라우드 연결 설정이 필요해요. supabase-config.js에 프로젝트 URL과 anon key를 입력하면 사용할 수 있어요.";notice.classList.add("warning");form.querySelectorAll("input,button").forEach(x=>x.disabled=true);$("resetPassword").disabled=true;}
 else{notice.textContent="클라우드 서비스 연결 준비 완료";notice.classList.add("connected");}
 apiAuthRecoveryListener();
 function apiAuthRecoveryListener(){const api=client();if(api){api.auth.onAuthStateChange(event=>{if(event==="PASSWORD_RECOVERY")setMode("recovery");});}document.addEventListener("moamoa:password-recovery",()=>setMode("recovery"));if((window.MOAMOA_CLOUD&&window.MOAMOA_CLOUD.passwordRecovery)||new URLSearchParams(location.hash.slice(1)).get("type")==="recovery")setMode("recovery");}
 form.addEventListener("submit",async e=>{
  e.preventDefault();const api=client();if(!api){showMessage("Supabase 설정을 먼저 완료해주세요.",true);return;}
  const email=$("email").value.trim(),password=$("password").value;if((mode==="signup"||mode==="recovery")&&(!/(?=.*[A-Za-z])(?=.*\d).{8,}/.test(password))){showMessage("비밀번호는 영문과 숫자를 포함해 8자 이상 입력해주세요.",true);$("password").focus();return;}const redirectUrl="https://hongjw321.github.io/moamoa/auth.html";submit.disabled=true;showMessage("처리 중이에요...");
  try{
   if(mode==="recovery"){
    if(password!==$("passwordConfirm").value)throw new Error("새 비밀번호가 서로 일치하지 않아요.");
    const {error}=await api.auth.updateUser({password});if(error)throw error;
    try{await api.auth.signOut({scope:"local"});}catch(signOutError){console.warn("Sign out after password reset:",signOutError);}
    $("password").value="";$("passwordConfirm").value="";setMode("login");showMessage("비밀번호가 변경됐어요. 새 비밀번호로 로그인해 주세요.");
   }else if(mode==="signup"){
    const fullName=$("fullName").value.trim(),nickname=$("nickname").value.trim(),phone=$("phone").value.trim(),address=$("address").value.trim();if(!fullName||!nickname)throw new Error("이름과 닉네임을 입력해주세요.");if(!$("signupConsent").checked)throw new Error("이용약관과 개인정보 처리방침에 동의해주세요.");const {data,error}=await api.auth.signUp({email,password,options:{emailRedirectTo:redirectUrl,data:{full_name:fullName,nickname,phone,address,terms_accepted_at:new Date().toISOString(),policy_version:"2026-11-28"}}});if(error)throw error;
    showMessage(data.session?"회원가입이 완료됐어요.":"인증 메일을 확인한 뒤 로그인해주세요.");
   }else{
    const {error}=await api.auth.signInWithPassword({email,password});if(error)throw error;
    showMessage("로그인 성공! 내 컬렉션을 불러오고 있어요.");
    setTimeout(()=>location.href="mypage.html",900);
   }
  }catch(err){showMessage(err.message||"요청을 처리하지 못했어요.",true);}
  finally{submit.disabled=false;}
 });
 $("resendConfirmation").addEventListener("click",async()=>{
  const api=client(),email=$("email").value.trim();if(!api)return showMessage("Supabase 설정이 필요해요.",true);if(!email)return showMessage("인증 메일을 받을 이메일을 먼저 입력해주세요.",true);
  try{const {error}=await api.auth.resend({type:"signup",email,options:{emailRedirectTo:"https://hongjw321.github.io/moamoa/auth.html"}});if(error)throw error;showMessage("인증 메일을 다시 보냈어요. 새 메일의 링크를 눌러주세요.");}catch(err){showMessage(err.message||"인증 메일을 다시 보내지 못했어요.",true);}
 });
 $("resetPassword").addEventListener("click",async()=>{
  const api=client(),email=$("email").value.trim();if(!api)return showMessage("Supabase 설정이 필요해요.",true);if(!email)return showMessage("비밀번호 재설정 메일을 받을 이메일을 입력해주세요.",true);
  try{const {error}=await api.auth.resetPasswordForEmail(email,{redirectTo:"https://hongjw321.github.io/moamoa/auth.html"});if(error)throw error;showMessage("비밀번호 재설정 메일을 보냈어요.");}catch(err){showMessage(err.message,true);}
 });
 $("deleteAccount").addEventListener("click",async()=>{
  const api=client();
  if(!api)return showMessage("클라우드 연결을 확인할 수 없어요.",true);
  if(!window.confirm("회원 탈퇴를 진행할까요? 탈퇴하면 계정과 서버에 저장된 컬렉션·출석 기록이 삭제되며 되돌릴 수 없습니다."))return;
  if(prompt("정말 탈퇴하려면 탈퇴 라고 입력해 주세요.")!=="탈퇴")return showMessage("회원 탈퇴가 취소됐어요.");
  const button=$("deleteAccount");button.disabled=true;showMessage("회원 탈퇴를 처리하고 있어요...");
  try{
   const {data,error}=await api.functions.invoke("delete-account",{body:{confirmation:"DELETE_MY_ACCOUNT"}});
   if(error)throw error;
   if(!data||data.deleted!==true)throw new Error("서버에서 계정 삭제 완료를 확인하지 못했어요.");
   try{await api.auth.signOut({scope:"local"});}catch(signOutError){console.warn("Local session cleanup after account deletion:",signOutError);}
   try{localStorage.removeItem("moamoa_demo_v2");localStorage.removeItem("moamoa_cloud_owner");}catch(storageError){console.warn("Local account cache cleanup:",storageError);}
   showMessage("회원 탈퇴가 완료됐어요. 이용해 주셔서 감사합니다.");
   setTimeout(()=>location.href="index.html",1200);
  }catch(err){
   showMessage(err.message||"회원 탈퇴에 실패했어요. 잠시 후 다시 시도해 주세요.",true);
   button.disabled=false;
  }
 });
 $("signOut").addEventListener("click",async()=>{const api=client();if(api){const {error}=await api.auth.signOut();if(error)showMessage(error.message,true);else location.reload();}});
 document.addEventListener("moamoa:cloud-ready",e=>{if(mode==="recovery")return;$("authForms").hidden=true;$("signedInPanel").hidden=false;$("signedInEmail").textContent=e.detail.user.email||"로그인 완료";notice.textContent="클라우드 동기화 연결됨";notice.classList.add("connected");});
 document.addEventListener("moamoa:signed-out",()=>{$("authForms").hidden=false;$("signedInPanel").hidden=true;});
 if(client())client().auth.getSession().then(({data})=>{if(data.session&&mode!=="recovery"){$("authForms").hidden=true;$("signedInPanel").hidden=false;$("signedInEmail").textContent=data.session.user.email||"로그인 완료";}});
})();
