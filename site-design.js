(function(){
  "use strict";
  const $=selector=>document.querySelector(selector);
  const safeUrl=value=>{
    const text=String(value||"").trim();
    if(!text)return "";
    if(/^https:\/\//i.test(text))return text;
    if(/^[a-zA-Z0-9_./#?=&%-]{1,300}$/.test(text))return text;
    return "";
  };
  const setText=(node,value)=>{
    if(!node||typeof value!=="string")return;
    const icons=Array.from(node.children).filter(child=>child.tagName==="IMG");
    node.replaceChildren(...icons);
    if(icons.length)node.appendChild(document.createTextNode(value));
    else node.textContent=value;
  };
  function pagesConfig(pages,key){
    if(!pages||typeof pages!=="object")return null;
    const allowed=["gacha","collection","character","shop","event","mypage","orders","auth","terms","privacy","payment-success"];
    return allowed.includes(key)?(pages[key]||null):null;
  }
  function apply(settings){
    if(!settings||typeof settings!=="object")return;
    const hero=settings.hero||{},theme=settings.theme||{},sections=settings.sections||{},homeArt=settings.home_art||{};
    const header=settings.header||{},footer=settings.footer||{},popup=settings.popup||{};
    const root=document.documentElement;
    if(/^#[0-9a-fA-F]{6}$/.test(theme.background||"")){root.style.setProperty("--moa-editor-bg",theme.background);document.body.style.backgroundImage="linear-gradient("+theme.background+", #fff)";}
    if(/^#[0-9a-fA-F]{6}$/.test(theme.accent||""))root.style.setProperty("--moa-editor-accent",theme.accent);
    if(/^#[0-9a-fA-F]{6}$/.test(theme.text||""))root.style.setProperty("--moa-editor-text",theme.text);
    let themeStyle=$("#moamoa-editor-theme-style");
    if(!themeStyle){themeStyle=document.createElement("style");themeStyle.id="moamoa-editor-theme-style";document.head.appendChild(themeStyle);}
    const accent=/^#[0-9a-fA-F]{6}$/.test(theme.accent||"")?theme.accent:"#e66d98";
    const foreground=/^#[0-9a-fA-F]{6}$/.test(theme.text||"")?theme.text:"#79465d";
    themeStyle.textContent=".btn.pink,.moa-main-cta,.moa-site-popup-cta{background:"+accent+"!important;border-color:"+accent+"!important}.eyebrow,.moa-ribbon,.chip{color:"+accent+"!important}.heading h2,.moa-hero-copy h1,.moa-hero-sub,.moamoa-brand b{color:"+foreground+"!important}.moa-hero-copy h1 em{color:"+accent+"!important}.top nav a:hover{color:"+accent+"!important;background:"+accent+"18!important}";

    setText($(".moamoa-brand b"),header.logo_text||"MOAMOA");
    setText($(".moamoa-brand small"),header.tagline||"Collect Your Little Friends!");
    const logo=$(".moamoa-brand img"),logoUrl=safeUrl(header.logo_image_url);if(logo&&logoUrl)logo.src=logoUrl;
    const navLabels=header.menu_labels||["홈","가챠","캐릭터 도감","샵","이벤트"];
    const navLinks=Array.from(document.querySelectorAll("#nav a"));
    navLinks.slice(0,5).forEach((node,index)=>setText(node,navLabels[index]||["홈","가챠","캐릭터 도감","샵","이벤트"][index]));
    setText($("footer>b"),footer.title||"MOAMOA");
    const footerSpans=document.querySelectorAll("footer>span");
    setText(footerSpans[0],footer.copy||"작은 행운을 모으는 곳, 모아모아");
    setText($("footer>small"),footer.notice||"© 2026 MOAMOA · Demo");

    const main=$(".moa-home-v2");
    if(main){
      const home$=selector=>main.querySelector(selector);
      setText(home$(".moa-ribbon"),hero.eyebrow||"♥ 귀여움이 가득한 특별한 세상! ♥");
      const title=home$(".moa-hero-copy h1");
      if(title&&typeof hero.title==="string"&&hero.title){
        const parts=hero.title.split("\n");
        title.replaceChildren(document.createTextNode(parts.shift()||""));
        if(parts.length){title.appendChild(document.createElement("br"));const em=document.createElement("em");em.textContent=parts.join(" ");title.appendChild(em);}
      }
      setText(home$(".moa-hero-sub"),hero.subtitle||"지금 바로, 귀여운 친구들을 만나보세요!");
      const cta=home$(".moa-main-cta");
      if(cta){
        if(typeof hero.button_label==="string"&&hero.button_label){
          const icon=cta.querySelector("span");cta.textContent=hero.button_label+" ";if(icon)cta.appendChild(icon);
        }
        const href=safeUrl(hero.button_url);if(href)cta.href=href;
      }
      const heroSection=home$(".moa-hero-reference");
      const heroImage=home$(".moa-hero-real-art img");
      const imageUrl=safeUrl(hero.image_url);
      if(heroSection&&imageUrl){
        heroSection.style.setProperty("--moa-hero-uploaded-bg","url("+JSON.stringify(imageUrl)+")");
        heroSection.classList.add("has-uploaded-hero-background");
        if(heroImage)heroImage.hidden=true;
      }else if(heroSection){
        heroSection.classList.remove("has-uploaded-hero-background");
        heroSection.style.removeProperty("--moa-hero-uploaded-bg");
        if(heroImage)heroImage.hidden=false;
      }
      const homeArtImages=[
        [".feature-new > img",homeArt.new_character],
        [".feature-event > img",homeArt.welcome_event],
        [".season-promo > img",homeArt.season_event],
        [".rankitems > div:nth-child(1) img",homeArt.rank_1],
        [".rankitems > div:nth-child(2) img",homeArt.rank_2],
        [".rankitems > div:nth-child(3) img",homeArt.rank_3]
      ];
      homeArtImages.forEach(([selector,url])=>{const node=home$(selector),safe=safeUrl(url);if(node&&safe&&node.src!==safe)node.src=safe;});
      const gachaPromo=home$(".home-capsule-art");
      const gachaPromoUrl=safeUrl(homeArt.gacha_promo);
      if(gachaPromo){
        let gachaPromoImage=gachaPromo.querySelector(".home-gacha-editor-art");
        if(gachaPromoUrl){
          if(!gachaPromoImage){gachaPromoImage=document.createElement("img");gachaPromoImage.className="home-gacha-editor-art";gachaPromoImage.alt="모아모아 가챠 홍보 이미지";gachaPromo.appendChild(gachaPromoImage);}
          if(gachaPromoImage.src!==gachaPromoUrl)gachaPromoImage.src=gachaPromoUrl;
          gachaPromo.classList.add("has-editor-image");
        }else{
          gachaPromoImage?.remove();
          gachaPromo.classList.remove("has-editor-image");
        }
      }
      const nodes={quick_links:home$(".moa-quick-links"),intro:home$(".moa-intro-strip"),showcase:home$(".showcase-tiles"),products:home$(".home-products"),daily:home$(".season-promo"),promotions:home$("#homePromotions")};
      const grouped=new Map();
      Object.entries(nodes).forEach(([key,node])=>{
        if(!node)return;
        const config=sections[key]||{};const defaultHidden=(key==="quick_links"||key==="intro");node.hidden=config.visible===false||(config.visible===undefined&&defaultHidden);
        const parent=node.parentElement;if(!grouped.has(parent))grouped.set(parent,[]);
        grouped.get(parent).push({node,sort:Number.isFinite(Number(config.sort))?Number(config.sort):0,key});
      });
      grouped.forEach((items,parent)=>{
        items.sort((a,b)=>a.sort-b.sort);
        items.forEach(item=>parent.appendChild(item.node));
      });
      const headingSelectors={intro:".moa-intro-strip h2",showcase:".feature-new h2",products:".home-products h3",daily:".season-promo h2",promotions:"#homePromotions .heading h2"};
      const headingDefaults={intro:"열세 친구의 세계",showcase:"열세 친구가 모두 모였어요!",products:"추천 아이템",daily:"오늘의 작은 행운",promotions:"지금 진행 중인 혜택"};
      Object.entries(headingSelectors).forEach(([key,selector])=>setText(home$(selector),sections[key]?.title||headingDefaults[key]));
    }
    if(!main){
      const pageKey=String(location.pathname.split("/").pop()||"index.html").replace(/\.html$/i,"");
      const pageConfig=pagesConfig(settings.pages,pageKey);
      if(pageConfig){
        const pageMain=$("main");
        const heading=pageMain?.querySelector(".heading h2, .section h2, h1");
        const subtitle=pageMain?.querySelector(".heading p, .section .heading p, .section > p");
        const eyebrow=pageMain?.querySelector(".heading .eyebrow, .section .eyebrow");
        const pageImageUrl=safeUrl(pageConfig.image_url);
        const imageHost=pageMain?.querySelector(".section")||pageMain;
        let pageImage=imageHost?.querySelector(":scope > .moamoa-page-editor-image");
        if(pageImageUrl&&imageHost){
          if(!pageImage){pageImage=document.createElement("div");pageImage.className="moamoa-page-editor-image";const img=document.createElement("img");img.alt="";pageImage.appendChild(img);imageHost.insertBefore(pageImage,imageHost.firstElementChild);}
          const img=pageImage.querySelector("img");if(img&&img.src!==pageImageUrl)img.src=pageImageUrl;
        }else if(pageImage){pageImage.remove();}
        if(pageConfig.title)setText(heading,pageConfig.title);
        if(pageConfig.subtitle)setText(subtitle,pageConfig.subtitle);
        if(pageConfig.eyebrow)setText(eyebrow,pageConfig.eyebrow);
        if(pageConfig.title)document.title=pageConfig.title+" | MOAMOA";
      }
    }
    if(main&&popup.enabled===true&&popup.title){
      let alreadyShown=false;try{alreadyShown=sessionStorage.getItem("moamoa-home-popup-dismissed")==="1";}catch(_){}
      if(!alreadyShown&&!$("#moamoaSitePopup")){
        const overlay=document.createElement("div");overlay.id="moamoaSitePopup";overlay.className="moa-site-popup-backdrop";
        const panel=document.createElement("section");panel.className="moa-site-popup";panel.setAttribute("role","dialog");panel.setAttribute("aria-modal","true");panel.setAttribute("aria-labelledby","moaSitePopupTitle");
        const close=document.createElement("button");close.type="button";close.className="moa-site-popup-close";close.setAttribute("aria-label","팝업 닫기");close.textContent="×";
        const heading=document.createElement("h2");heading.id="moaSitePopupTitle";heading.textContent=popup.title;
        panel.append(close,heading);
        const imageUrl=safeUrl(popup.image_url);if(imageUrl){const img=document.createElement("img");img.src=imageUrl;img.alt="";panel.appendChild(img);}
        if(popup.body){const body=document.createElement("p");body.textContent=popup.body;panel.appendChild(body);}
        const buttonUrl=safeUrl(popup.button_url);if(buttonUrl&&popup.button_label){const link=document.createElement("a");link.href=buttonUrl;link.className="moa-site-popup-cta";link.textContent=popup.button_label;panel.appendChild(link);}
        overlay.appendChild(panel);document.body.appendChild(overlay);
        const dismiss=()=>{overlay.remove();try{sessionStorage.setItem("moamoa-home-popup-dismissed","1");}catch(_){}};
        close.addEventListener("click",dismiss);overlay.addEventListener("click",event=>{if(event.target===overlay)dismiss();});
      }
    }
    document.dispatchEvent(new CustomEvent("moamoa:site-design-applied",{detail:{settings}}));
    document.documentElement.classList.remove("moa-design-pending");
  }
  document.addEventListener("moamoa:site-design-ready",event=>apply(event.detail?.settings));
  window.MOAMOA_SITE_DESIGN={apply};
})();