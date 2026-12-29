#!/usr/bin/env python3
"""Responsive browser smoke tests for the gacha page and manager-managed characters."""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from threading import Thread
import sys
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

server = ThreadingHTTPServer(("127.0.0.1", 0), lambda *a, **kw: QuietHandler(*a, directory=str(ROOT), **kw))
Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/gacha.html"
failures = []

def check(ok, message):
    if not ok:
        failures.append(message)

with sync_playwright() as p:
    browser = p.chromium.launch()
    viewports = [
        (1440, 900, "desktop"),
        (1024, 768, "tablet-landscape"),
        (768, 1024, "tablet-portrait"),
        (390, 844, "mobile"),
        (360, 740, "mobile-small"),
    ]
    for width, height, label in viewports:
        page = browser.new_page(viewport={"width": width, "height": height})
        page.route("https://**/*", lambda route: route.abort())
        errors = []
        page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_function("typeof window.MOAMOA_CHARACTER_CATALOG === 'function'")
        page.evaluate("""() => {
          const settings = {
            characters: [
              {id:'tori', name:'토리', animal:'토끼', rarity:'전설', variety:'드워프 토끼'},
              {id:'custom_fox_123', name:'별이', animal:'여우', rarity:'에픽', variety:'사막여우'}
            ],
            character_art: {custom_fox_123:'assets/tori.svg'},
            profile_character_art: {custom_fox_123:'assets/tori.svg'}
          };
          document.dispatchEvent(new CustomEvent('moamoa:site-design-applied', {detail:{settings}}));
          document.dispatchEvent(new CustomEvent('moamoa:character-catalog-ready', {
            detail:{characterIds:['tori','custom_fox_123']}
          }));
        }""")
        page.wait_for_function("""() => {
          const item=window.MOAMOA_CHARACTER_CATALOG?.().find(person=>person.id==='custom_fox_123');
          return item?.name==='별이' && item?.img==='assets/tori.svg' &&
            window.MOAMOA_IS_CHARACTER_AVAILABLE?.('custom_fox_123')===true;
        }""")
        check(page.locator("#paidDraw").count()==1, f"{label}: one-draw action missing")
        check(page.locator("#paidDraw10").count()==1, f"{label}: ten-draw action missing")
        check(page.locator("#ticketPackages").count()==1, f"{label}: ticket packages missing")
        check(page.locator("#ticket-history").count()==1, f"{label}: ticket history section missing")
        check(page.locator("#paidDraw").is_disabled(), f"{label}: guest must not be able to use paid draw")
        check(page.locator("#paidDraw10").is_disabled(), f"{label}: guest must not be able to use ten-draw")
        check(page.locator("#gachaAnimalSelect option").all_text_contents().__str__().find("여우")>=0,
              f"{label}: manager-added animal group is absent from draw filter")
        check(page.locator("#gachaFriendRoster").inner_text().find("별이")>=0,
              f"{label}: manager-added character is absent from gacha catalogue")
        check(page.locator("#ticket-charge").is_visible(), f"{label}: ticket charge section hidden")
        check(page.locator("#ticket-history").is_visible(), f"{label}: ticket history section hidden")
        metrics=page.evaluate("""() => ({
          viewport:innerWidth,
          document:document.documentElement.scrollWidth,
          body:document.body.scrollWidth,
          draw:document.querySelector('#paidDraw')?.getBoundingClientRect().toJSON(),
          draw10:document.querySelector('#paidDraw10')?.getBoundingClientRect().toJSON(),
          charge:document.querySelector('#ticket-charge')?.getBoundingClientRect().toJSON(),
          history:document.querySelector('#ticket-history')?.getBoundingClientRect().toJSON()
        })""")
        check(metrics["document"]<=width+2 and metrics["body"]<=width+2,
              f"{label}: horizontal overflow ({metrics['document']}px document for {width}px viewport)")
        check(metrics["draw"] and metrics["draw10"] and metrics["draw"]["width"]>0 and metrics["draw10"]["width"]>0,
              f"{label}: draw actions have no visible layout box")
        check(metrics["charge"]["width"]>0 and metrics["history"]["width"]>0,
              f"{label}: ticket sections have no visible layout box")
        if width<=760:
            check(page.locator(".hamb").is_visible(), f"{label}: mobile navigation toggle missing")
        else:
            check(page.locator("#nav").is_visible(), f"{label}: desktop/tablet navigation missing")
        failures.extend(f"{label}: browser runtime error: {error}" for error in errors)
        print(f"GACHA_LAYOUT {label}: {metrics}")
        page.close()
    browser.close()
server.shutdown()

if failures:
    print("\\n".join("FAIL: "+failure for failure in failures))
    sys.exit(1)
print(f"Gacha browser smoke tests passed at {len(viewports)} viewport sizes, including manager-managed character injection.")
