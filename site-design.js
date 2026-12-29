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
  let activeSiteSettings={};
  let managedIconsById={};
  function setManagedIcon(node,id){
    if(!node)return;
    node.querySelectorAll(":scope > .moa-managed-icon").forEach(image=>image.remove());
    const icon=managedIconsById[String(id||"")];
    node.querySelectorAll(":scope > img:not(.moa-managed-icon)").forEach(image=>{
      if(!Object.prototype.hasOwnProperty.call(image.dataset,"moaIconOriginalDisplay"))image.dataset.moaIconOriginalDisplay=image.style.display||"";
      image.style.display=icon?"none":image.dataset.moaIconOriginalDisplay;
    });
    if(!icon)return;
    const image=document.createElement("img");image.className="moa-managed-icon";image.src=safeUrl(icon.url);image.alt="";
    image.setAttribute("aria-hidden","true");image.loading="lazy";image.decoding="async";
    image.style.cssText="width:1.15em;height:1.15em;object-fit:contain;vertical-align:-0.2em;margin-right:.38em;display:inline-block";
    node.insertBefore(image,node.firstChild);
  }
  // Preserve the editor's empty-art placeholders when uploaded artwork cannot load.
  const setImageSource=(node,url,fallbackUrl="")=>{
    if(!node)return;
    const primary=url||"",fallback=fallbackUrl||"";
    const requestKey=primary+"|"+fallback;
    if(node.dataset.moaImageRequest===requestKey&&node.getAttribute("src"))return;
    node.dataset.moaImageRequest=requestKey;
    node.onerror=null;
    node.decoding="async";
    const isFeatured=node.classList.contains("new-character-slot")||node.classList.contains("gift-art-slot");
    node.loading=isFeatured?"eager":"lazy";
    if("fetchPriority" in node)node.fetchPriority=isFeatured?"high":"auto";
    node.style.visibility="hidden";
    const reveal=source=>{
      if(node.dataset.moaImageRequest!==requestKey)return;
      node.onerror=null;
      node.onload=()=>{
        if(node.dataset.moaImageRequest===requestKey)node.style.visibility="";
      };
      node.onerror=()=>{
        if(node.dataset.moaImageRequest!==requestKey)return;
        node.removeAttribute("src");
        node.style.visibility="";
      };
      node.setAttribute("src",source);
      if(node.complete&&node.naturalWidth>0)node.style.visibility="";
    };
    const probeSource=source=>{
      if(!source){
        if(node.dataset.moaImageRequest===requestKey){node.removeAttribute("src");node.style.visibility="";}
        return;
      }
      const probe=new Image();
      probe.onload=()=>reveal(source);
      probe.onerror=()=>{
        if(node.dataset.moaImageRequest!==requestKey)return;
        if(source===primary&&fallback)probeSource(fallback);
        else{node.removeAttribute("src");node.style.visibility="";}
      };
      probe.src=source;
    };
    probeSource(primary||fallback);
  };
  const setBackgroundArtwork=(node,url)=>{
    if(!node)return;
    node.dataset.moaArtworkUrl=url||"";
    node.style.removeProperty("background-image");
    node.classList.remove("has-art");
    const showCatalogueFallback=()=>{
      const fallbackUrl=node.dataset.moaCatalogueImage||"";
      if(!fallbackUrl)return;
      const fallbackProbe=new Image();
      fallbackProbe.onload=()=>{
        if(node.dataset.moaArtworkUrl!==(url||"")||node.dataset.moaCatalogueImage!==fallbackUrl)return;
        node.style.setProperty("background-image","url("+JSON.stringify(fallbackUrl)+")","important");
      };
      fallbackProbe.src=fallbackUrl;
    };
    if(!url){showCatalogueFallback();return;}
    const probe=new Image();
    probe.onload=()=>{
      if(node.dataset.moaArtworkUrl!==url)return;
      node.style.setProperty("background-image","url("+JSON.stringify(url)+")","important");
      node.classList.add("has-art");
    };
    probe.onerror=()=>{
      if(node.dataset.moaArtworkUrl!==url)return;
      node.classList.remove("has-art");
      showCatalogueFallback();
    };
    probe.src=url;
  };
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
    activeSiteSettings=settings;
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
    const logo=$(".moamoa-brand img"),logoUrl=safeUrl(header.logo_image_url);
    if(logo){
      logo.dataset.moaLogoRequest=logoUrl;
      if(logoUrl){
        const logoProbe=new Image();
        logoProbe.onload=()=>{if(logo.dataset.moaLogoRequest===logoUrl)logo.src=logoUrl;};
        logoProbe.src=logoUrl;
      }
    }
    const navLabels=Array.isArray(header.menu_labels)?header.menu_labels:null;
    const navLinks=Array.from(document.querySelectorAll("#nav a"));
    const icons=Array.isArray(settings.icons)?settings.icons:[];
    managedIconsById=Object.fromEntries(icons.filter(item=>item&&item.id&&safeUrl(item.url)).map(item=>[String(item.id),item]));
    if(navLabels)navLinks.slice(0,5).forEach((node,index)=>setText(node,navLabels[index]));
    const menuIconKeys=Array.isArray(header.menu_icon_keys)?header.menu_icon_keys:[];
    navLinks.slice(0,5).forEach((node,index)=>setManagedIcon(node,menuIconKeys[index]||""));
    document.querySelectorAll("[data-moa-icon]").forEach(node=>setManagedIcon(node,node.getAttribute("data-moa-icon")));
    window.MOAMOA_ICONS={get:id=>managedIconsById[String(id||"")]||null,apply:(node,id)=>setManagedIcon(node,id),all:icons};
    setText($("footer>b"),footer.title);
    const footerSpans=document.querySelectorAll("footer>span");
    setText(footerSpans[0],footer.copy);
    setText($("footer>small"),footer.notice);

    const main=$(".moa-home-v2");
    if(main){
      const home$=selector=>main.querySelector(selector);
      setText(home$(".moa-ribbon"),hero.eyebrow);
      const title=home$(".moa-hero-copy h1");
      if(title){
        const titleImageUrl=safeUrl(hero.title_image_url);
        title.classList.add("moa-title-art-pending");
        title.classList.remove("has-title-art");
        title.replaceChildren();
        title.dataset.moaTitleImageRequest=titleImageUrl;
        if(titleImageUrl){
          const image=new Image();
          image.className="moa-hero-title-art";
          image.alt=typeof hero.title==="string"&&hero.title?hero.title.replace(/\n/g," "):"모아모아와 함께하는 행복한 캐릭터 수집";
          image.decoding="async";
          const revealTitleImage=()=>{
            if(title.dataset.moaTitleImageRequest!==titleImageUrl)return;
            title.replaceChildren(image);
            title.classList.add("has-title-art");
            title.classList.remove("moa-title-art-pending");
          };
          image.onload=revealTitleImage;
          image.onerror=()=>{
            if(title.dataset.moaTitleImageRequest!==titleImageUrl)return;
            title.replaceChildren();
            title.classList.remove("has-title-art");
            title.classList.add("moa-title-art-pending");
          };
          image.src=titleImageUrl;
          if(image.complete&&image.naturalWidth>0)revealTitleImage();
        }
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
        heroSection.dataset.moaHeroImageUrl=imageUrl;
        heroSection.classList.remove("has-uploaded-hero-background");
        heroSection.style.removeProperty("--moa-hero-uploaded-bg");
        if(heroImage)heroImage.hidden=true;
        const probe=new Image();
        probe.onload=()=>{
          if(heroSection.dataset.moaHeroImageUrl!==imageUrl)return;
          heroSection.style.setProperty("--moa-hero-uploaded-bg","url("+JSON.stringify(imageUrl)+")");
          heroSection.classList.add("has-uploaded-hero-background");
          if(heroImage)heroImage.hidden=true;
        };
        probe.onerror=()=>{
          if(heroSection.dataset.moaHeroImageUrl!==imageUrl)return;
          heroSection.classList.remove("has-uploaded-hero-background");
          heroSection.style.removeProperty("--moa-hero-uploaded-bg");
          if(heroImage)heroImage.hidden=false;
        };
        probe.src=imageUrl;
      }else if(heroSection){
        heroSection.dataset.moaHeroImageUrl="";
        heroSection.classList.remove("has-uploaded-hero-background");
        heroSection.style.removeProperty("--moa-hero-uploaded-bg");
        if(heroImage)heroImage.hidden=false;
      }
      const homeArtImages=[
        [".feature-new > img",homeArt.new_character,""],
        [".feature-event > img",homeArt.gacha_promo||homeArt.welcome_event,""],
        [".rankitems > div:nth-child(1) img",homeArt.rank_1,""],
        [".rankitems > div:nth-child(2) img",homeArt.rank_2,""],
        [".rankitems > div:nth-child(3) img",homeArt.rank_3,""]
      ];
      homeArtImages.forEach(([selector,url,fallback])=>{const node=home$(selector);setImageSource(node,safeUrl(url),fallback);});
      ["product_1","product_2","product_3","product_4"].forEach((key,index)=>{
        const node=home$(".product-grid .home-product-item:nth-child("+(index+1)+") .product-art-slot");
        const safe=safeUrl(homeArt[key]);
        if(node)setBackgroundArtwork(node,safe);
      });
      const seasonArt=home$(".home-card-season .spring-art-slot");
      const seasonArtUrl=safeUrl(homeArt.season_event);
      if(seasonArt){
        seasonArt.dataset.moaArtworkUrl=seasonArtUrl||"";
        seasonArt.style.removeProperty("background-image");
        if(seasonArtUrl){
          const probe=new Image();
          probe.onload=()=>{
            if(seasonArt.dataset.moaArtworkUrl===seasonArtUrl)
              seasonArt.style.setProperty("background-image","url("+JSON.stringify(seasonArtUrl)+")","important");
          };
          probe.onerror=()=>{if(seasonArt.dataset.moaArtworkUrl===seasonArtUrl)seasonArt.style.removeProperty("background-image");};
          probe.src=seasonArtUrl;
        }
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
      const homeIconMap=settings.home_icon_map&&typeof settings.home_icon_map==="object"?settings.home_icon_map:{};
      document.querySelectorAll("[data-moa-icon-slot]").forEach(node=>setManagedIcon(node,homeIconMap[node.getAttribute("data-moa-icon-slot")]||""));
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
          const img=pageImage.querySelector("img");
          if(img&&img.dataset.moaPageImageUrl!==pageImageUrl){
            img.dataset.moaPageImageUrl=pageImageUrl;
            img.loading="lazy";img.decoding="async";img.alt="";
            img.removeAttribute("src");img.style.visibility="hidden";
            const pageImageProbe=new Image();
            pageImageProbe.onload=()=>{
              if(img.dataset.moaPageImageUrl!==pageImageUrl)return;
              img.src=pageImageUrl;img.style.visibility="";
            };
            pageImageProbe.onerror=()=>{
              if(img.dataset.moaPageImageUrl===pageImageUrl)pageImage.remove();
            };
            pageImageProbe.src=pageImageUrl;
          }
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
        const imageUrl=safeUrl(popup.image_url);if(imageUrl){const img=document.createElement("img");img.src=imageUrl;img.alt="";img.onerror=()=>img.remove();panel.appendChild(img);}
        if(popup.body){const body=document.createElement("p");body.id="moaSitePopupDescription";body.textContent=popup.body;panel.setAttribute("aria-describedby",body.id);panel.appendChild(body);}
        const buttonUrl=safeUrl(popup.button_url);if(buttonUrl&&popup.button_label){const link=document.createElement("a");link.href=buttonUrl;link.className="moa-site-popup-cta";link.textContent=popup.button_label;panel.appendChild(link);}
        overlay.appendChild(panel);
        const previousFocus=document.activeElement;
        const previousBodyOverflow=document.body.style.overflow;
        document.body.style.overflow="hidden";
        document.body.appendChild(overlay);
        const focusable=()=>Array.from(panel.querySelectorAll('a[href],button:not([disabled]),[tabindex]:not([tabindex="-1"])')).filter(node=>!node.hidden&&node.getClientRects().length>0);
        const dismiss=()=>{overlay.remove();document.body.style.overflow=previousBodyOverflow;document.removeEventListener("keydown",handlePopupKeydown,true);if(previousFocus&&typeof previousFocus.focus==="function")previousFocus.focus();try{sessionStorage.setItem("moamoa-home-popup-dismissed","1");}catch(_){}};
        const handlePopupKeydown=event=>{
          if(event.key==="Escape"){event.preventDefault();dismiss();return;}
          if(event.key!=="Tab")return;
          const items=focusable();
          if(!items.length){event.preventDefault();close.focus();return;}
          const first=items[0],last=items[items.length-1],activeIndex=items.indexOf(document.activeElement);
          if(event.shiftKey&&activeIndex<=0){event.preventDefault();last.focus();}
          else if(!event.shiftKey&&(activeIndex===-1||activeIndex===items.length-1)){event.preventDefault();first.focus();}
        };
        close.addEventListener("click",dismiss);
        overlay.addEventListener("click",event=>{if(event.target===overlay)dismiss();});
        document.addEventListener("keydown",handlePopupKeydown,true);
        close.focus();
      }
    }
    document.dispatchEvent(new CustomEvent("moamoa:site-design-applied",{detail:{settings}}));
    document.documentElement.classList.remove("moa-design-pending");
  }
  // Homepage category tiles are navigation only. Their artwork comes exclusively from manager uploads.
  function renderHomepageCategories(){
    const grid=$(".home-products .product-grid");
    if(!grid)return;
    const cards=Array.from(grid.querySelectorAll(".home-product-item"));
    const configured=activeSiteSettings?.home_categories?.visible;
    const selected=Array.isArray(configured)
      ?configured.map(value=>String(value||"").trim()).filter(value=>value&&value!=="기타")
      :["케이스","키링","그립톡","스티커"];
    const categories=[...new Set(selected)];
    const entries=categories.length>4
      ?[...categories.slice(0,3).map(name=>({name,href:"shop.html?category="+encodeURIComponent(name)})),
        {name:"전체 카테고리",href:"shop.html",all:true}]
      :categories.map(name=>({name,href:"shop.html?category="+encodeURIComponent(name)}));
    const productsCard=grid.closest(".home-card-products");
    if(productsCard){
      productsCard.dataset.productCount=String(entries.length);
      productsCard.dataset.categoryCount=String(categories.length);
      productsCard.classList.remove("has-single-product");
    }
    const artKeys=["product_1","product_2","product_3","product_4"];
    cards.forEach((card,index)=>{
      const entry=entries[index];
      card.hidden=!entry;
      if(!entry)return;
      card.href=entry.href;
      card.setAttribute("aria-label",entry.name+" 카테고리 보기");
      const art=card.querySelector(".product-art-slot");
      const title=card.querySelector("b");
      const caption=card.querySelector("small");
      if(title){title.textContent=entry.name;setManagedIcon(title,entry.all?"":(activeSiteSettings?.category_icon_map?.[entry.name]||""));}
      if(caption)caption.textContent=entry.all?"전체 굿즈 둘러보기 ›":"카테고리 둘러보기 ›";
      if(art){
        const uploadedArtwork=safeUrl(activeSiteSettings?.home_art?.[artKeys[index]]);
        setBackgroundArtwork(art,uploadedArtwork);
      }
    });
    const notice=$(".home-products .notice");
    if(notice)notice.hidden=entries.length>0;
  }
  document.addEventListener("moamoa:site-design-ready",event=>{apply(event.detail?.settings);renderHomepageCategories();});
  window.MOAMOA_SITE_DESIGN={apply};
})();