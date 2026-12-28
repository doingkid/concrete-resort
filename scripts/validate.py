#!/usr/bin/env python3
"""生成物の検証: 内部リンク切れ、JSON-LDの妥当性とエンティティ整合、
canonical/sitemap/robots、必須ファイル、料金表記の整合（回ごとのpriceと
offersの一致、基本ルールの有料例外注記）。"""
import json, re, sys
from pathlib import Path
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
_cfg = json.loads((ROOT / "site.config.json").read_text())
BASE = _cfg["base_url"].rstrip("/")
INDEXNOW_KEY = _cfg.get("indexnow_key", "")
GOOGLE_SITE_VERIFICATION = _cfg.get("google_site_verification", "")
PREFIX = urlparse(BASE).path.rstrip("/")
errors = []

for f in ["index.html", "en/index.html", "about/index.html", "en/about/index.html",
          "events/index.html", "en/events/index.html", "sitemap.xml", "robots.txt", "llms.txt", "404.html", ".nojekyll", "_headers",
          "favicon.png", "apple-touch-icon.png"]:
    if not (OUT / f).exists():
        errors.append(f"missing: {f}")

# Google Search Console verification meta must survive regeneration
if not GOOGLE_SITE_VERIFICATION:
    errors.append("google_site_verification missing in site.config.json")
else:
    _tag = f'<meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}">'
    for _f in ["index.html", "en/index.html"]:
        _p = OUT / _f
        if _p.exists() and _tag not in _p.read_text(encoding="utf-8"):
            errors.append(f"google-site-verification meta missing: {_f}")

htmls = sorted(OUT.rglob("*.html"))
defined_ids = set()   # @ids defined anywhere on the site
references = []       # (page, @id) pure references {"@id": ...}
page_graphs = {}

def collect(node, page):
    if isinstance(node, dict):
        if set(node) == {"@id"}:
            references.append((page, node["@id"]))
        elif "@id" in node and "@type" in node:
            defined_ids.add(node["@id"])
        for v in node.values():
            collect(v, page)
    elif isinstance(node, list):
        for v in node:
            collect(v, page)

for h in htmls:
    rel = str(h.relative_to(OUT))
    text = h.read_text(encoding="utf-8")
    for href in re.findall(r'href="(/[^"#]*)"', text):
        r = href[len(PREFIX):] if PREFIX and href.startswith(PREFIX + "/") else href
        target = OUT / r.lstrip("/")
        if href.endswith("/"):
            target = target / "index.html"
        if not target.exists():
            errors.append(f"broken link {href} in {rel}")
    graphs = []
    for ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        try:
            data = json.loads(ld)
        except Exception as e:
            errors.append(f"invalid JSON-LD in {rel}: {e}")
            continue
        graphs.append(data)
        collect(data, rel)
    page_graphs[rel] = graphs
    if "doingkid.github.io" in text:
        errors.append(f"old GitHub Pages URL remains in {rel}")

# Entity graph: every page defines the brand entities; every @id reference
# resolves to an entity defined somewhere on the site.
for rel, graphs in page_graphs.items():
    types = [n.get("@type") for g in graphs for n in g.get("@graph", [])]
    for required in ["WebSite", "Organization", "Place", "BreadcrumbList"]:
        if required not in types:
            errors.append(f"{required} missing in JSON-LD of {rel}")
for page, ref in references:
    if ref.startswith(BASE) and ref not in defined_ids:
        errors.append(f"unresolved @id reference {ref} in {page}")

events = json.loads((ROOT / "data/events.json").read_text())["events"]
for e in events:
    for prefix in ["", "en/"]:
        rel = f"{prefix}events/{e['date']}/index.html"
        if not (OUT / rel).exists():
            errors.append(f"missing event page {prefix}{e['date']}")
            continue
        nodes = [n for g in page_graphs.get(rel, []) for n in g.get("@graph", [])]
        music = [n for n in nodes if n.get("@type") == "MusicEvent"]
        if len(music) != 1:
            errors.append(f"MusicEvent count {len(music)} in {rel}")
            continue
        m = music[0]
        for field in ["@id", "name", "startDate", "endDate", "eventStatus",
                      "location", "organizer", "description", "url"]:
            if field not in m:
                errors.append(f"MusicEvent.{field} missing in {rel}")
        if not str(m.get("startDate", "")).endswith("+09:00"):
            errors.append(f"MusicEvent.startDate lacks +09:00 in {rel}")
        # Admission consistency: offers must match events.json price.
        # Unknown price (no field) must not publish offers / free claims;
        # paid editions must not claim free entry or require donation wording.
        price = e.get("price")
        desc = m.get("description", "")
        if price is None:
            if "offers" in m or "isAccessibleForFree" in m:
                errors.append(f"MusicEvent offers present despite unknown price in {rel}")
            if "エントランスフリー" in desc or "Free entry" in desc:
                errors.append(f"MusicEvent claims free entry despite unknown price in {rel}")
        else:
            if m.get("offers", {}).get("price") != price:
                errors.append(f"MusicEvent offer price != events.json price ({price}) in {rel}")
            if m.get("isAccessibleForFree") is not (price == 0):
                errors.append(f"MusicEvent isAccessibleForFree mismatch in {rel}")
            if price > 0:
                if f"¥{price:,}" not in desc:
                    errors.append(f"MusicEvent description lacks paid amount in {rel}")
                if "エントランスフリー" in desc or "Free entry" in desc:
                    errors.append(f"MusicEvent claims free entry for paid edition in {rel}")
            if price == 0 and e.get("donation"):
                if "ドネーション歓迎" not in desc and "donations welcome" not in desc.lower():
                    errors.append(f"donation wording missing for donation edition in {rel}")
        if e.get("guests") and not m.get("performer"):
            errors.append(f"MusicEvent performer missing in {rel}")
        if e.get("flyer") and "image" not in m:
            errors.append(f"MusicEvent image missing in {rel}")

# Brand music/style (data/brand.json is the single source): reflected in
# Organization knowsAbout/keywords and llms.txt; per-edition MusicEvents
# must NOT carry the brand genre list (not every genre is played each time).
brand = json.loads((ROOT / "data/brand.json").read_text())
for rel in ["index.html", "en/index.html", "about/index.html", "en/about/index.html"]:
    nodes = [n for g in page_graphs.get(rel, []) for n in g.get("@graph", [])]
    org = next((n for n in nodes if n.get("@type") == "Organization"), {})
    for kw in brand["music_keywords"]:
        if kw not in org.get("knowsAbout", []):
            errors.append(f"Organization.knowsAbout missing {kw} in {rel}")
    for kw in brand["style_keywords"]:
        if kw not in org.get("keywords", []):
            errors.append(f"Organization.keywords missing {kw} in {rel}")
for rel, graphs in page_graphs.items():
    for n in [x for g in graphs for x in g.get("@graph", [])]:
        if n.get("@type") == "MusicEvent" and "genre" in n:
            errors.append(f"MusicEvent must not carry brand genre list in {rel}")
llms = (OUT / "llms.txt").read_text(encoding="utf-8") if (OUT / "llms.txt").exists() else ""
for kw in brand["music_keywords"] + brand["style_keywords"]:
    if kw not in llms:
        errors.append(f"llms.txt missing brand keyword {kw}")
# Brand-level admission copy must keep the paid-edition exception
# (basic rule is free/donation, but some editions are paid).
for rel, needle in [("index.html", "回によって有料"), ("en/index.html", "some editions are paid"),
                    ("about/index.html", "回によって有料"), ("en/about/index.html", "some editions are paid"),
                    ("events/index.html", "回によって有料"), ("en/events/index.html", "some editions are paid"),
                    ("404.html", "回によって有料")]:
    text = (OUT / rel).read_text(encoding="utf-8") if (OUT / rel).exists() else ""
    if needle not in text:
        errors.append(f"paid-edition exception wording missing in {rel}")
if "回によって有料" not in llms or "some editions are paid" not in llms:
    errors.append("paid-edition exception wording missing in llms.txt")
# Venue floor distinction: restaurant 4F, event space 3F (external listings
# show 4F, which otherwise reads as the event floor).
if "お店は同じ建物の4階で、イベント会場は3階" not in llms:
    errors.append("venue floor distinction missing in llms.txt")
for rel in ["about/index.html", "en/about/index.html"]:
    text = (OUT / rel).read_text(encoding="utf-8") if (OUT / rel).exists() else ""
    para = brand["music_paragraph_ja" if rel == "about/index.html" else "music_paragraph_en"]
    if para[:40] not in text:
        errors.append(f"brand music paragraph missing in {rel}")

# sitemap: every loc exists on disk, all event pages listed
try:
    root = ET.parse(OUT / "sitemap.xml").getroot()
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in root.findall(".//sm:loc", ns)]
    for loc in locs:
        if not loc.startswith(BASE):
            errors.append(f"sitemap loc outside base URL: {loc}")
            continue
        target = OUT / loc[len(BASE):].lstrip("/")
        if loc.endswith("/"):
            target = target / "index.html"
        if not target.exists():
            errors.append(f"sitemap loc has no page: {loc}")
    for e in events:
        for prefix in ["", "en/"]:
            if f"{BASE}/{prefix}events/{e['date']}/" not in locs:
                errors.append(f"sitemap missing {prefix}events/{e['date']}/")
except Exception as e:
    errors.append(f"sitemap.xml parse error: {e}")

# robots: search/answer crawlers must not be blocked
robots = (OUT / "robots.txt").read_text(encoding="utf-8") if (OUT / "robots.txt").exists() else ""
for bot in ["Googlebot", "Bingbot", "OAI-SearchBot", "ChatGPT-User", "PerplexityBot"]:
    if f"User-agent: {bot}" not in robots:
        errors.append(f"robots.txt does not explicitly allow {bot}")
if "Disallow: /" in robots:
    errors.append("robots.txt blocks crawling")
if f"Sitemap: {BASE}/sitemap.xml" not in robots:
    errors.append("robots.txt sitemap line missing/wrong")

# IndexNow: key configured and verification file generated with exact body
if not INDEXNOW_KEY:
    errors.append("indexnow_key missing in site.config.json")
else:
    key_file = OUT / f"{INDEXNOW_KEY}.txt"
    if not key_file.exists():
        errors.append("IndexNow key file missing in docs/")
    elif key_file.read_text(encoding="utf-8") != INDEXNOW_KEY:
        errors.append("IndexNow key file body is not exactly the key")

# Security headers: _headers must carry the required set (generated by
# generate.py; CSP must keep allowing Maps iframe + Web Analytics).
_headers = (OUT / "_headers").read_text(encoding="utf-8") if (OUT / "_headers").exists() else ""
for _h in ["Strict-Transport-Security:", "Content-Security-Policy:",
           "frame-ancestors 'none'", "X-Frame-Options: DENY",
           "X-Content-Type-Options: nosniff", "Referrer-Policy:",
           "Permissions-Policy:", "https://www.google.com",
           "https://static.cloudflareinsights.com", "https://cloudflareinsights.com"]:
    if _h not in _headers:
        errors.append(f"_headers missing: {_h}")

# Structure: header nav order (Home/About/Archive/FAQ anchor), FAQ section id,
# visible breadcrumb matching BreadcrumbList, prev/next links on event pages.
for rel, faq_href in [("index.html", 'href="/#faq"'), ("en/index.html", 'href="/en/#faq"')]:
    text = (OUT / rel).read_text(encoding="utf-8") if (OUT / rel).exists() else ""
    nav_html = text.split("</nav>")[0]
    order = [nav_html.find(f">{label}<") for label in ["Home", "About", "Archive", "FAQ"]]
    if any(i < 0 for i in order) or order != sorted(order):
        errors.append(f"header nav order wrong in {rel}")
    if faq_href not in text:
        errors.append(f"FAQ anchor link missing in {rel}")
    if 'id="faq"' not in text:
        errors.append(f"FAQ section id missing in {rel}")
    # Home order: intro/basic info before past editions, FAQ last
    sections = [text.find(marker) for marker in
                ['class="visit-section"', 'class="shell archive-section"', 'id="faq"']]
    if any(i < 0 for i in sections) or sections != sorted(sections):
        errors.append(f"home section order wrong in {rel}")
for rel, graphs in page_graphs.items():
    if rel in ("index.html", "en/index.html", "404.html"):
        continue
    text = (OUT / rel).read_text(encoding="utf-8")
    if 'class="breadcrumb"' not in text:
        errors.append(f"visible breadcrumb missing in {rel}")
        continue
    for n in [x for g in graphs for x in g.get("@graph", [])]:
        if n.get("@type") == "BreadcrumbList":
            for item in n.get("itemListElement", []):
                if item.get("name", "") not in text:
                    errors.append(f"breadcrumb name not visible in {rel}: {item.get('name')}")
for e in events:
    for prefix in ["", "en/"]:
        rel = f"{prefix}events/{e['date']}/index.html"
        text = (OUT / rel).read_text(encoding="utf-8") if (OUT / rel).exists() else ""
        if 'class="shell event-nav"' not in text:
            errors.append(f"event prev/next nav missing in {rel}")

if errors:
    print("\n".join(errors)); sys.exit(1)
print(f"OK: {len(htmls)} html files, {len(events)} events, no broken links, "
      f"JSON-LD entity graph consistent ({len(defined_ids)} entities, {len(references)} references)")
