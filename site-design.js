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
  const hasText=value=>typeof value==="string"&&value.trim().length>0;
  const setText=(node,value)=>{
    if(!node||!hasText(value))return;
    const icons=Array.from(node.children).filter(child=>child.tagName==="IMG");
    node.replaceChildren(...icons);
    if(icons.length)node.appendChild(document.createTextNode(value));
    else node.textContent=value;
  };
  const setButtonLabel=(button,value)=>{
    if(!button||!hasText(value))return;
    const arrow=button.querySelector(":scope > span:not(.gift-icon-slot)");
    const textNodes=Array.from(button.childNodes).filter(node=>node.nodeType===Node.TEXT_NODE);
    const labelNode=textNodes.shift()||document.createTextNode("");
    labelNode.nodeValue=value+" ";
    if(!labelNode.parentNode)button.insertBefore(labelNode,arrow||null);
    textNodes.forEach(node=>node.remove());
  };
  function pagesConfig(pages,key){
    if(!pages||typeof pages!=="object")return null;
    const allowed=["gacha","collection","character","shop","event","mypage","orders","auth","terms","privacy","payment-success"];
    return allowed.includes(key)?(pages[key]||null):null;
  }
  function apply(settings){
    if(!settings||typeof settings!=="object")return;
    const hero=settings.hero||{},theme=settings.theme||{},sections=settings.sections||{},homeArt=settings.home_art||{},characterArt=settings.character_art||{};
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

    setText($(".moamoa-brand b"),header.logo_text);
    setText($(".moamoa-brand small"),header.tagline);
    const logo=$(".moamoa-brand img"),logoUrl=safeUrl(header.logo_image_url);if(logo&&logoUrl)logo.src=logoUrl;
    const navLabels=Array.isArray(header.menu_labels)?header.menu_labels:null;
    const navLinks=Array.from(document.querySelectorAll("#nav a"));
    if(navLabels)navLinks.slice(0,5).forEach((node,index)=>setText(node,navLabels[index]));
    setText($("footer>b"),footer.title);
    const footerSpans=document.querySelectorAll("footer>span");
    setText(footerSpans[0],footer.copy);
    setText($("footer>small"),footer.notice);

    const main=$(".moa-home-v2");
    if(main){
      const home$=selector=>main.querySelector(selector);
      setText(home$(".moa-ribbon"),hero.eyebrow);
      const title=home$(".moa-hero-copy h1");
      if(title&&typeof hero.title==="string"&&hero.title){
        const parts=hero.title.split("\n");
        title.replaceChildren(document.createTextNode(parts.shift()||""));
        if(parts.length){title.appendChild(document.createElement("br"));const em=document.createElement("em");em.textContent=parts.join(" ");title.appendChild(em);}
      }
      setText(home$(".moa-hero-sub"),hero.subtitle);
      const cta=home$(".moa-main-cta");
      if(cta){
        setButtonLabel(cta,hero.button_label);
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
        [".rankitems > div:nth-child(1) img",homeArt.rank_1],
        [".rankitems > div:nth-child(2) img",homeArt.rank_2],
        [".rankitems > div:nth-child(3) img",homeArt.rank_3],
        [".home-profile-art-slot",homeArt.profile_art]
      ];
      homeArtImages.forEach(([selector,url])=>{const node=home$(selector),safe=safeUrl(url);if(!node)return;if(safe){if(node.src!==safe)node.src=safe;}else node.removeAttribute("src");});
      ["product_1","product_2","product_3","product_4"].forEach((key,index)=>{
        const node=home$(".product-grid .home-product-item:nth-child("+(index+1)+") .product-art-slot");
        const safe=safeUrl(homeArt[key]);
        if(node){if(safe){node.style.setProperty("background-image","url("+JSON.stringify(safe)+")","important");node.classList.add("has-art");}
          else{node.style.removeProperty("background-image");node.classList.remove("has-art");}}
      });
      const seasonArt=home$(".home-card-season .spring-art-slot");
      const seasonArtUrl=safeUrl(homeArt.gacha_promo||homeArt.season_event);
      if(seasonArt){
        if(seasonArtUrl)seasonArt.style.setProperty("background-image","url("+JSON.stringify(seasonArtUrl)+")","important");
        else seasonArt.style.removeProperty("background-image");
      }
      const nodes={quick_links:home$(".moa-quick-links"),intro:home$(".moa-intro-strip"),showcase:home$(".showcase-tiles"),products:home$(".home-products"),daily:home$(".season-promo"),promotions:home$("#homePromotions")};
      Object.entries(nodes).forEach(([key,node])=>{
        if(!node)return;
        const config=sections[key]||{};const defaultHidden=(key==="quick_links"||key==="intro");
        node.hidden=config.visible===false||(config.visible===undefined&&defaultHidden);
      });
      // Preserve the reference design row order regardless of editor sort values.
      const lowerRow=home$(".home-lower"),productsCard=home$(".home-products"),seasonCard=home$(".home-card-season");
      if(lowerRow&&productsCard&&seasonCard)lowerRow.insertBefore(productsCard,seasonCard);
      const headingSelectors={intro:".moa-intro-strip h2",showcase:".feature-new h2",products:".home-products .section-title-row h2",daily:".season-promo h2",promotions:"#homePromotions .heading h2"};
      Object.entries(headingSelectors).forEach(([key,selector])=>setText(home$(selector),sections[key]?.title));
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