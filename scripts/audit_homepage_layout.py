#!/usr/bin/env python3
"""Responsive browser smoke tests for homepage layout and guest/member states."""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
import sys
from playwright.sync_api import sync_playwright

ALLOWED_EXTERNAL_PREFIXES = (
    "https://gugyczralmtvowfhulqe.supabase.co/",
    "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2",
    "https://fonts.googleapis.com/",
    "https://fonts.gstatic.com/",
)

def route_public_assets(route):
    url = route.request.url
    if url.startswith(ALLOWED_EXTERNAL_PREFIXES):
        route.continue_()
    else:
        route.abort()

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / "artifacts"
ARTIFACTS.mkdir(exist_ok=True)

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

server = ThreadingHTTPServer(("127.0.0.1", 0), lambda *a, **kw: QuietHandler(*a, directory=str(ROOT), **kw))
Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/index.html"
failures = []

def check(ok, message):
    if not ok:
        failures.append(message)

def box(page, selector):
    return page.locator(selector).bounding_box()

def overlaps(a, b):
    return not (a["x"] + a["width"] <= b["x"] + 1 or
                b["x"] + b["width"] <= a["x"] + 1 or
                a["y"] + a["height"] <= b["y"] + 1 or
                b["y"] + b["height"] <= a["y"] + 1)

with sync_playwright() as p:
    browser = p.chromium.launch()
    viewports = [
        (1920, 1080, "desktop-wide"),
        (1440, 900, "desktop"),
        (1024, 768, "tablet-landscape"),
        (768, 1024, "tablet-portrait"),
        (390, 844, "mobile"),
        (360, 740, "mobile-small"),
    ]
    # The hero headline must never expose fallback text during refresh.
    title_page = browser.new_page(viewport={"width": 1440, "height": 900})
    title_page.route("https://**/*", route_public_assets)
    title_page.goto(url, wait_until="domcontentloaded")
    title = title_page.locator(".moa-hero-copy h1")
    check(title.inner_text().strip() == "", "hero title: legacy headline text is present in initial HTML")
    check(not title.is_visible(), "hero title: artwork-only heading is visible before settings load")
    title_page.wait_for_function("!!window.MOAMOA_SITE_DESIGN?.apply", timeout=8000)
    title_page.evaluate("""() => window.MOAMOA_SITE_DESIGN.apply({
      hero: { title_image_url: "assets/hero-characters.svg", title: "MOAMOA title artwork" }
    })""")
    title_page.wait_for_function("""() => {
      const heading=document.querySelector('.moa-hero-copy h1');
      const image=heading?.querySelector('img.moa-hero-title-art');
      return heading && !heading.classList.contains('moa-title-art-pending') &&
        image && image.complete && image.naturalWidth>0;
    }""", timeout=8000)
    check(title.is_visible(), "hero title: configured title artwork did not become visible")
    title_page.close()

    for width, height, label in viewports:
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.route("https://**/*", route_public_assets)
        runtime_errors = []
        page.on("pageerror", lambda error: runtime_errors.append(error.stack or str(error)))
        page.add_init_script("""
          window.__moaAudit = { siteDesignReady: false, siteDesignApplied: false, productReady: false };
          document.addEventListener('moamoa:site-design-ready', () => {
            window.__moaAudit.siteDesignReady = true;
          });
          document.addEventListener('moamoa:site-design-applied', event => {
            window.__moaAudit.siteDesignApplied = true;
            window.__moaAudit.settings = event.detail?.settings || {};
          });
          document.addEventListener('moamoa:products-ready', event => {
            window.__moaAudit.productReady = true;
            window.__moaAudit.productCount = Array.isArray(event.detail?.products) ? event.detail.products.length : 0;
          });
        """)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("!document.body.classList.contains('home-auth-pending')", timeout=8000)
        try:
            page.wait_for_function("window.__moaAudit?.siteDesignApplied === true", timeout=12000)
            page.wait_for_function("window.__moaAudit?.productReady === true", timeout=10000)
            page.wait_for_function("""() => {
              const settings=window.__moaAudit?.settings||{};
              const hero=settings.hero||{}, art=settings.home_art||{}, header=settings.header||{};
              const loaded=image=>!!image&&image.complete&&image.naturalWidth>0;
              const imageFor=selector=>document.querySelector(selector);
              const heroReady=!hero.image_url||document.querySelector('.moa-hero-reference')?.classList.contains('has-uploaded-hero-background');
              const titleReady=!hero.title_image_url||loaded(imageFor('.moa-hero-copy h1 img.moa-hero-title-art'));
              const logoReady=!header.logo_image_url||loaded(imageFor('.moamoa-brand img'));
              const featureReady=!art.new_character||loaded(imageFor('.new-character-slot'));
              const giftReady=!(art.gacha_promo||art.welcome_event)||loaded(imageFor('.gift-art-slot'));
              return heroReady&&titleReady&&logoReady&&featureReady&&giftReady;
            }""", timeout=12000)
        except Exception:
            failures.append(f"{label}: homepage design settings were not applied")

        required = [
            (".moamoa-brand", "logo"),
            (".moa-hero-sub", "hero subtitle"),
            (".moa-main-cta", "main CTA"),
            (".showcase-tiles", "feature row"),
            (".home-lower", "lower row"),
            (".home-card-new", "new-character card"),
            (".home-card-rank", "TOP 3 card"),
            (".home-card-gacha", "gacha card"),
            (".home-card-products", "recommended-products card"),
            (".home-card-season", "season card"),
        ]
        for selector, name in required:
            item = page.locator(selector)
            check(item.count() == 1 and item.is_visible(), f"{label}: {name} missing or hidden")

        hero_heading = page.locator(".moa-hero-copy h1")
        check(hero_heading.count() == 1, f"{label}: artwork-only hero heading container missing")
        check(hero_heading.inner_text().strip() == "",
              f"{label}: removed hero headline text must never return")
        title_state = page.evaluate("""() => {
          const heading=document.querySelector('.moa-hero-copy h1');
          const titleImage=heading?.querySelector('img.moa-hero-title-art');
          const settings=window.__moaAudit?.settings||{};
          const expectsTitleImage=!!settings.hero?.title_image_url;
          return {expectsTitleImage, loaded:!!titleImage&&titleImage.complete&&titleImage.naturalWidth>0,
            visible:!!titleImage&&getComputedStyle(heading).visibility!=='hidden'};
        }""")
        if title_state["expectsTitleImage"]:
            check(title_state["loaded"] and title_state["visible"],
                  f"{label}: configured separate hero title artwork did not load")
        else:
            check(not hero_heading.is_visible(),
                  f"{label}: text heading must remain hidden when the banner image contains its title")
        art_state = page.evaluate("""() => {
          const hero=document.querySelector('.moa-hero-reference');
          const title=document.querySelector('.moa-hero-copy h1 img');
          const logo=document.querySelector('.moamoa-brand img');
          const feature=document.querySelector('.new-character-slot');
          const gift=document.querySelector('.gift-art-slot');
          const loaded = image => !!image && image.complete && image.naturalWidth > 0;
          return {
            heroBackground: getComputedStyle(hero).backgroundImage !== 'none',
            titleImage: loaded(title),
            logoImage: loaded(logo),
            featureImage: loaded(feature),
            giftImage: loaded(gift)
          };
        }""")
        design_state = page.evaluate("""() => {
          const settings=window.__moaAudit?.settings||{};
          const hero=settings.hero||{}, art=settings.home_art||{}, header=settings.header||{};
          return {
            expectsHero:!!hero.image_url,
            expectsFeature:!!art.new_character,
            expectsGift:!!(art.gacha_promo||art.welcome_event),
            expectsLogo:!!header.logo_image_url
          };
        }""")
        check(not design_state["expectsHero"] or art_state["heroBackground"],
              f"{label}: configured hero background is not visible")
        check(not design_state["expectsLogo"] or art_state["logoImage"],
              f"{label}: configured MOAMOA logo did not load")
        check(not design_state["expectsFeature"] or art_state["featureImage"],
              f"{label}: configured new-character artwork did not load")
        check(not design_state["expectsGift"] or art_state["giftImage"],
              f"{label}: configured gacha feature artwork did not load")

        check(not page.locator(".profile-links").is_visible(),
              f"{label}: guest profile links should be hidden")
        check(not page.locator(".profile-collection").is_visible(),
              f"{label}: guest collection panel should be hidden")
        check(page.locator("#homeProfileCta").is_visible(), f"{label}: guest login CTA missing")
        check(not page.locator("#homeLogoutButton").is_visible(), f"{label}: guest logout action exposed")
        try:
            page.wait_for_function("""() => {
              const grid=document.querySelector('.home-card-rank .rankitems');
              if(!grid?.classList.contains('rank-ready'))return false;
              const cards=[...grid.children].filter(card=>!card.hidden);
              return cards.length===3&&cards.every(card=>{
                const image=card.querySelector('img');
                return image&&!image.hidden&&image.complete&&image.naturalWidth>0;
              });
            }""", timeout=12000)
        except Exception:
            failures.append(f"{label}: TOP 3 must show three loaded character portraits")

        rank_text = page.evaluate("""() => [...document.querySelectorAll('.home-card-rank .rankitems > div')].filter(card=>!card.hidden).map(card=>{
          const name=card.querySelector('b'), meta=card.querySelector('small');
          const visible=node=>!!node&&getComputedStyle(node).display!=='none'&&getComputedStyle(node).visibility!=='hidden'&&node.getBoundingClientRect().height>0;
          return {name:name?.textContent?.trim()||'',meta:meta?.textContent?.trim()||'',nameVisible:visible(name),metaVisible:visible(meta)};
        })""")
        check(len(rank_text)==3 and all(item["name"] and item["meta"] and item["nameVisible"] and item["metaVisible"] for item in rank_text),
              f"{label}: TOP 3 character names and rarity/ownership labels must remain visible; got {rank_text}")

        rank_geometry = page.evaluate("""() => [...document.querySelectorAll('.home-card-rank .rankitems > div')].filter(card=>!card.hidden).map(card=>{
          const art=card.querySelector('.rank-art'), name=card.querySelector('b'), meta=card.querySelector('small');
          const a=art?.getBoundingClientRect(), n=name?.getBoundingClientRect(), m=meta?.getBoundingClientRect();
          return {artWidth:a?.width||0,artHeight:a?.height||0,nameTop:n?.top||0,artBottom:a?.bottom||0,
            metaTop:m?.top||0,nameBottom:n?.bottom||0};
        })""")
        min_portrait = 104 if width > 900 else 80
        check(len(rank_geometry)==3 and all(item["artWidth"]>=min_portrait and item["artHeight"]>=min_portrait for item in rank_geometry),
              f"{label}: TOP 3 character portraits must stay enlarged (minimum {min_portrait}px); got {rank_geometry}")
        check(all(item["nameTop"]>=item["artBottom"]-1 and item["nameTop"]-item["artBottom"]<=18 for item in rank_geometry),
              f"{label}: TOP 3 names must sit close beneath the enlarged portraits; got {rank_geometry}")
        check(all(item["metaTop"]>=item["nameBottom"]-1 and item["metaTop"]-item["nameBottom"]<=10 for item in rank_geometry),
              f"{label}: TOP 3 rarity labels must sit directly beneath character names; got {rank_geometry}")

        metrics = page.evaluate("""() => ({
          viewport: innerWidth,
          docWidth: document.documentElement.scrollWidth,
          bodyWidth: document.body.scrollWidth,
          canvas: document.querySelector('.home-canvas').getBoundingClientRect().toJSON(),
          feature: document.querySelector('.showcase-tiles').getBoundingClientRect().toJSON(),
          lower: document.querySelector('.home-lower').getBoundingClientRect().toJSON()
        })""")
        if metrics["docWidth"] > width + 2 or metrics["bodyWidth"] > width + 2:
            offenders = page.evaluate("""() => [...document.querySelectorAll('body *')].map(el => {
              const r = el.getBoundingClientRect(), c = getComputedStyle(el);
              return {tag:el.tagName,id:el.id,cls:typeof el.className==='string'?el.className:'',left:Math.round(r.left),right:Math.round(r.right),width:Math.round(r.width),display:c.display,visibility:c.visibility};
            }).filter(x => x.display!=='none' && x.visibility!=='hidden' && (x.right>innerWidth+1 || x.left < -1))
              .sort((a,b)=>b.right-a.right).slice(0,18)""")
            print(f"OVERFLOW {label}: viewport={width}, document={metrics['docWidth']}, body={metrics['bodyWidth']}, offenders={offenders}")
        check(metrics["docWidth"] <= width + 2 and metrics["bodyWidth"] <= width + 2,
              f"{label}: horizontal page overflow")
        check(metrics["feature"]["bottom"] <= metrics["lower"]["top"] + 3,
              f"{label}: feature row overlaps lower row")

        feature_cards = [box(page, s) for s in (".home-card-new", ".home-card-rank", ".home-card-gacha")]
        lower_cards = [box(page, s) for s in (".home-card-products", ".home-card-season")]
        for group_name, group in (("feature", feature_cards), ("lower", lower_cards)):
            for i, first in enumerate(group):
                for second in group[i + 1:]:
                    check(not overlaps(first, second), f"{label}: {group_name} cards overlap")

        if width > 900:
            check(not overlaps(box(page, ".moa-hero-copy"), box(page, ".home-mypage-card")),
                  f"{label}: hero copy overlaps account panel")
            check(not overlaps(box(page, ".moamoa-brand"), box(page, ".moamoa-top .main-nav")),
                  f"{label}: logo overlaps navigation")
            check(metrics["lower"]["bottom"] <= metrics["canvas"]["bottom"] + 3,
                  f"{label}: lower row is clipped by the desktop canvas")
        else:
            check(page.locator(".moamoa-top .hamb").is_visible(), f"{label}: mobile menu button missing")
            check(not page.locator(".moamoa-top .main-nav").is_visible(),
                  f"{label}: mobile menu should start collapsed")
            page.locator(".moamoa-top .hamb").click()
            check(page.locator(".moamoa-top .main-nav").is_visible(),
                  f"{label}: mobile menu failed to open")
            page.locator(".moamoa-top .hamb").click()
            check(not page.locator(".moamoa-top .main-nav").is_visible(),
                  f"{label}: mobile menu failed to close")

        product_state = page.evaluate("""() => {
          const section=document.querySelector('.home-card-products');
          const visible=[...section.querySelectorAll('.home-product-item')].filter(card=>!card.hidden);
          const grid=section.querySelector('.product-grid');
          const columns=getComputedStyle(grid).gridTemplateColumns.split(' ').filter(Boolean).length;
          const all=[...section.querySelectorAll('.home-product-item')];
          return {count:visible.length, declared:Number(section.dataset.productCount||0),
            single:section.classList.contains('has-single-product'), className:section.className,
            columns, cardWidths:visible.map(card=>Math.round(card.getBoundingClientRect().width)),
            hiddenStates:all.filter(card=>card.hidden).map(card=>getComputedStyle(card).display),
            gridWidth:Math.round(grid.getBoundingClientRect().width)};
        }""")
        check(product_state["count"] == product_state["declared"],
              f"{label}: recommendation count does not match visible product cards")
        check(all(state == "none" for state in product_state["hiddenStates"]),
              f"{label}: hidden recommendation cards are still occupying or showing in the layout")
        check(product_state["single"] == (product_state["count"] == 1),
              f"{label}: single-product layout state is inconsistent")
        expected_columns = 4 if width > 900 else 2
        print(f"PRODUCT_LAYOUT {label}: {product_state}")
        check(product_state["columns"] == expected_columns,
              f"{label}: recommendation grid should retain {expected_columns} columns regardless of catalogue count, got {product_state['columns']}")
        if product_state["single"]:
            max_single_width = product_state["gridWidth"] / expected_columns + 3
            check(product_state["cardWidths"][0] <= max_single_width,
                  f"{label}: one product must keep the same card width and position as the multi-item recommendation layout")

        page.screenshot(path=str(ARTIFACTS / f"homepage-{label}-guest.png"), full_page=True)

        # Exercise the multi-item catalogue state even when production currently has only one active item.
        page.evaluate("""() => document.dispatchEvent(new CustomEvent('moamoa:products-ready', {
          detail: { products: [1,2,3,4].map(index=>({id:'audit-'+index,name:'테스트 상품 '+index,category:'테스트 카테고리 '+index,price_krw:1000*index,is_active:true})) }
        }))""")
        page.wait_for_function("""() => {
          const section=document.querySelector('.home-card-products');
          return section?.dataset.categoryCount==='4'&&[...section.querySelectorAll('.home-product-item')].filter(card=>!card.hidden).length===4;
        }""", timeout=3000)
        multi_columns=page.evaluate("""() => {
          const grid=document.querySelector('.home-card-products .product-grid');
          return getComputedStyle(grid).gridTemplateColumns.split(' ').filter(Boolean).length;
        }""")
        expected_multi_columns=4 if width>900 else 2
        check(multi_columns==expected_multi_columns,
              f"{label}: four-item recommendations must use {expected_multi_columns} columns, got {multi_columns}")
        multi_geometry=page.evaluate("""() => [...document.querySelectorAll('.home-card-products .home-product-item')].filter(card=>!card.hidden).map(card=>{
          const r=card.getBoundingClientRect();
          return {x:r.x,y:r.y,width:r.width,height:r.height};
        })""")
        if width>900:
            check(len(multi_geometry)==4 and all(abs(item["y"]-multi_geometry[0]["y"])<=2 for item in multi_geometry),
                  f"{label}: desktop recommendations must remain in one horizontal row; got {multi_geometry}")
            check(all(multi_geometry[i]["x"]<multi_geometry[i+1]["x"] for i in range(3)),
                  f"{label}: desktop recommendation order must run left-to-right; got {multi_geometry}")
            check(max(item["width"] for item in multi_geometry)-min(item["width"] for item in multi_geometry)<=3,
                  f"{label}: desktop recommendation cards must have equal widths; got {multi_geometry}")
        else:
            check(len(multi_geometry)==4 and
                  abs(multi_geometry[0]["y"]-multi_geometry[1]["y"])<=2 and
                  abs(multi_geometry[2]["y"]-multi_geometry[3]["y"])<=2 and
                  multi_geometry[0]["y"]<multi_geometry[2]["y"],
                  f"{label}: mobile recommendations must use two columns across two rows; got {multi_geometry}")
        single_columns=page.evaluate("""() => {
          document.dispatchEvent(new CustomEvent('moamoa:products-ready', {
            detail:{products:[{id:'audit-single',name:'테스트 상품',category:'단일 카테고리',price_krw:1000,is_active:true}]}
          }));
          const grid=document.querySelector('.home-card-products .product-grid');
          return {columns:getComputedStyle(grid).gridTemplateColumns.split(' ').filter(Boolean).length,
                  visible:[...grid.querySelectorAll('.home-product-item')].filter(card=>!card.hidden).length};
        }""")
        check(single_columns.columns==expected_multi_columns and single_columns.visible===1,
              f"{label}: one-category homepage must show one category tile in the same {expected_multi_columns}-column grid, got {single_columns}")


        if label in ("desktop-wide", "mobile"):
            page.evaluate("""() => document.dispatchEvent(new CustomEvent('moamoa:cloud-ready', {
              detail: { user: { id: 'audit-user', user_metadata: { nickname: '테스트회원' } } }
            }))""")
            page.wait_for_timeout(100)
            check(page.locator(".profile-links").is_visible(),
                  f"{label}: signed-in profile links remain hidden")
            check(page.locator(".profile-collection").is_visible(),
                  f"{label}: signed-in collection panel remains hidden")
            check(page.locator("#homeLogoutButton").is_visible(),
                  f"{label}: signed-in logout action missing")
            check(not page.locator("#homeProfileCta").is_visible(),
                  f"{label}: signed-in login CTA should be hidden")
            page.screenshot(path=str(ARTIFACTS / f"homepage-{label}-member.png"), full_page=True)

        failures.extend(f"{label}: browser runtime error: {e}" for e in runtime_errors)
        page.close()
    browser.close()
server.shutdown()

if failures:
    print("\\n".join("FAIL: " + failure for failure in failures))
    sys.exit(1)
print(f"Homepage browser smoke tests passed at {len(viewports)} viewport sizes.")
print(f"Screenshots: {ARTIFACTS}")
