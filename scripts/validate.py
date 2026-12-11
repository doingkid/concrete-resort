#!/usr/bin/env python3
"""生成物の検証: 内部リンク切れ、JSON-LDの妥当性とエンティティ整合、
canonical/sitemap/robots、必須ファイル、ドネーション表記。"""
import json, re, sys
from pathlib import Path
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
BASE = json.loads((ROOT / "site.config.json").read_text())["base_url"].rstrip("/")
PREFIX = urlparse(BASE).path.rstrip("/")
errors = []

for f in ["index.html", "en/index.html", "about/index.html", "en/about/index.html",
          "events/index.html", "en/events/index.html", "sitemap.xml", "robots.txt", "llms.txt", "404.html", ".nojekyll"]:
    if not (OUT / f).exists():
        errors.append(f"missing: {f}")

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
    if "donation welcome" not in text.lower() and "ドネーション歓迎" not in text:
        errors.append(f"donation wording missing in {rel}")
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
                      "location", "organizer", "offers", "description", "url"]:
            if field not in m:
                errors.append(f"MusicEvent.{field} missing in {rel}")
        if not str(m.get("startDate", "")).endswith("+09:00"):
            errors.append(f"MusicEvent.startDate lacks +09:00 in {rel}")
        if m.get("offers", {}).get("price") != 0:
            errors.append(f"MusicEvent offer price is not 0 in {rel}")
        if e.get("guests") and not m.get("performer"):
            errors.append(f"MusicEvent performer missing in {rel}")
        if e.get("flyer") and "image" not in m:
            errors.append(f"MusicEvent image missing in {rel}")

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

if errors:
    print("\n".join(errors)); sys.exit(1)
print(f"OK: {len(htmls)} html files, {len(events)} events, no broken links, "
      f"JSON-LD entity graph consistent ({len(defined_ids)} entities, {len(references)} references)")
