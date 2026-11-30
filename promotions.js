(function(){
  const section=document.getElementById("homePromotions");
  const grid=document.getElementById("homePromotionGrid");
  if(!section||!grid)return;
  const escape=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  function safeHttps(value){
    if(!value)return "";
    try{const url=new URL(value);return url.protocol==="https:"?url.href:"";}catch{return "";}
  }
  document.addEventListener("moamoa:promotions-ready",event=>{
    const now=Date.now();
    const items=(Array.isArray(event.detail?.promotions)?event.detail.promotions:[])
      .filter(item=>item&&item.title&&(!item.ends_at||Date.parse(item.ends_at)>now))
      .sort((a,b)=>(Number(a.sort_order)||0)-(Number(b.sort_order)||0));
    if(!items.length){section.hidden=true;grid.replaceChildren();return;}
    grid.innerHTML=items.map(item=>{
      const image=safeHttps(item.image_url);
      const link=safeHttps(item.cta_url);
      const title=escape(item.title);
      const subtitle=escape(item.subtitle||"");
      const description=escape(item.description||"");
      const imageHtml=image?'<img class="home-promotion-art" src="'+escape(image)+'" alt="'+title+'" loading="lazy">':"";
      const buttonHtml=link&&item.cta_label?'<a class="btn pink" href="'+escape(link)+'" target="_blank" rel="noopener noreferrer">'+escape(item.cta_label)+' <b>›</b></a>':"";
      return '<article class="home-promotion-card '+(image?"":"no-image")+'">'+imageHtml+'<div class="home-promotion-copy">'+
        (subtitle?'<span class="promotion-subtitle">'+subtitle+'</span>':"")+
        '<h3>'+title+'</h3>'+(description?'<p>'+description+'</p>':"")+buttonHtml+'</div></article>';
    }).join("");
    section.hidden=false;
  });
})();