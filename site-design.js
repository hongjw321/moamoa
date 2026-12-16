(function(){
  "use strict";
  const main=document.querySelector(".moa-home-v2");
  if(!main)return;
  const $=selector=>main.querySelector(selector);
  const safeUrl=value=>{
    const text=String(value||"").trim();
    if(!text)return "";
    if(/^https:\/\//i.test(text))return text;
    if(/^[a-zA-Z0-9_./#?=&%-]{1,300}$/.test(text))return text;
    return "";
  };
  const setText=(node,value)=>{
    if(!node||typeof value!=="string")return;
    if(node.matches(".moa-hero-copy h1")){
      const parts=value.split("\n");
      node.replaceChildren(document.createTextNode(parts.shift()||""));
      if(parts.length){node.appendChild(document.createElement("br"));const em=document.createElement("em");em.textContent=parts.join(" ");node.appendChild(em);}
      return;
    }
    const icons=Array.from(node.children).filter(child=>child.tagName==="IMG");
    node.replaceChildren(...icons);
    if(icons.length)node.appendChild(document.createTextNode(value));
    else node.textContent=value;
  };
  function apply(settings){
    if(!settings||typeof settings!=="object")return;
    const hero=settings.hero||{},theme=settings.theme||{},sections=settings.sections||{};
    const root=document.documentElement;
    if(/^#[0-9a-fA-F]{6}$/.test(theme.background||""))root.style.setProperty("--moa-editor-bg",theme.background);
    if(/^#[0-9a-fA-F]{6}$/.test(theme.accent||""))root.style.setProperty("--moa-editor-accent",theme.accent);
    if(/^#[0-9a-fA-F]{6}$/.test(theme.text||""))root.style.setProperty("--moa-editor-text",theme.text);
    setText($(".moa-ribbon"),hero.eyebrow);
    setText($(".moa-hero-copy h1"),hero.title);
    setText($(".moa-hero-sub"),hero.subtitle);
    const cta=$(".moa-main-cta");
    if(cta){
      if(typeof hero.button_label==="string"&&hero.button_label)cta.firstChild.textContent=hero.button_label+" ";
      const href=safeUrl(hero.button_url);if(href)cta.href=href;
    }
    const image=$(".moa-hero-real-art img");
    const imageUrl=safeUrl(hero.image_url);
    if(image&&imageUrl)image.src=imageUrl;
    const nodes={
      quick_links:$(".moa-quick-links"),
      intro:$(".moa-intro-strip"),
      showcase:$(".showcase-tiles"),
      products:$(".home-products"),
      daily:$(".season-promo"),
      promotions:$("#homePromotions")
    };
    const grouped=new Map();
    Object.entries(nodes).forEach(([key,node])=>{
      if(!node)return;
      const config=sections[key]||{};
      node.hidden=config.visible===false;
      const parent=node.parentElement;
      if(!grouped.has(parent))grouped.set(parent,[]);
      grouped.get(parent).push({node,sort:Number.isFinite(Number(config.sort))?Number(config.sort):0,key});
    });
    grouped.forEach((items,parent)=>{
      items.sort((a,b)=>a.sort-b.sort||a.key.localeCompare(b.key));
      items.forEach(item=>parent.appendChild(item.node));
    });
    const headingSelectors={intro:".moa-intro-strip h2",showcase:".feature-new h2",products:".home-products h3",daily:".season-promo h2",promotions:"#homePromotions .heading h2"};
    const headingDefaults={intro:"열세 친구의 세계",showcase:"열세 친구가 모두 모였어요!",products:"추천 아이템",daily:"오늘의 작은 행운",promotions:"지금 진행 중인 혜택"};
    Object.entries(headingSelectors).forEach(([key,selector])=>setText($(selector),sections[key]?.title||headingDefaults[key]));
    document.dispatchEvent(new CustomEvent("moamoa:site-design-applied",{detail:{settings}}));
  }
  document.addEventListener("moamoa:site-design-ready",event=>apply(event.detail?.settings));
  window.MOAMOA_SITE_DESIGN={apply};
})();