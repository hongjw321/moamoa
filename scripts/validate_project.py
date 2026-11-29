#!/usr/bin/env python3
"""Static release checks for the MOAMOA website and installable app."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
ERRORS = []

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.local_refs = []
        self.primary_nav = []
        self.in_primary_nav = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav" and attrs.get("id") == "nav":
            self.in_primary_nav = True
        for key in ("src", "href"):
            value = attrs.get(key, "")
            if value and not value.startswith(("https://", "http://", "mailto:", "tel:", "data:", "#")):
                self.local_refs.append(value)
        if self.in_primary_nav and tag == "a":
            href = attrs.get("href", "")
            if href:
                self.primary_nav.append(href)

    def handle_endtag(self, tag):
        if tag == "nav" and self.in_primary_nav:
            self.in_primary_nav = False

def fail(message):
    ERRORS.append(message)

pages = sorted(ROOT.glob("*.html"))
for page in pages:
    parser = PageParser()
    parser.feed(page.read_text(encoding="utf-8"))
    for ref in parser.local_refs:
        target = ref.split("?", 1)[0].split("#", 1)[0]
        if target and not (page.parent / target).exists():
            fail(f"{page.name}: missing local asset {ref}")

# Core pages must share one consistent main navigation.
core_pages = ["index.html", "gacha.html", "collection.html", "character.html", "shop.html", "event.html"]
nav_signatures = {}
for name in core_pages:
    page = ROOT / name
    if not page.exists():
        fail(f"Missing core page: {name}")
        continue
    parser = PageParser()
    parser.feed(page.read_text(encoding="utf-8"))
    nav_signatures[name] = parser.primary_nav
expected = ["index.html", "gacha.html", "collection.html", "shop.html", "event.html"]
for name, nav in nav_signatures.items():
    if nav != expected:
        fail(f"{name}: primary navigation differs from expected order: {nav}")

manifest_path = ROOT / "manifest.webmanifest"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
for item in manifest.get("icons", []) + [
    icon for shortcut in manifest.get("shortcuts", [])
    for icon in shortcut.get("icons", [])
]:
    if not (ROOT / item["src"]).is_file():
        fail(f"Manifest icon missing: {item['src']}")
for shortcut in manifest.get("shortcuts", []):
    target = shortcut.get("url", "").split("?", 1)[0].lstrip("./")
    if target and not (ROOT / target).is_file():
        fail(f"Manifest shortcut target missing: {target}")

sw = (ROOT / "sw.js").read_text(encoding="utf-8")
match = re.search(r"const APP_SHELL = \\[([\\s\\S]*?)\\];", sw)
if not match:
    fail("Service worker APP_SHELL array not found")
else:
    for ref in re.findall(r"""["'](\\./[^"']+)["']""", match.group(1)):
        target = ref.removeprefix("./")
        if not (ROOT / target).is_file():
            fail(f"Service worker precache asset missing: {target}")

if ERRORS:
    print("\\n".join(ERRORS))
    sys.exit(1)
print(f"MOAMOA release validation passed: {len(pages)} HTML pages, {len(nav_signatures)} core navigation layouts, manifest and offline shell.")
