#!/usr/bin/env python3
"""生成物の検証: 内部リンク切れ、JSON-LDの妥当性、必須ファイル、ドネーション表記。"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
from urllib.parse import urlparse
PREFIX = urlparse(json.loads((ROOT / "site.config.json").read_text())["base_url"]).path.rstrip("/")
errors = []

for f in ["index.html", "en/index.html", "about/index.html", "en/about/index.html",
          "events/index.html", "en/events/index.html", "sitemap.xml", "robots.txt", "llms.txt", "404.html", ".nojekyll"]:
    if not (OUT / f).exists():
        errors.append(f"missing: {f}")

htmls = list(OUT.rglob("*.html"))
for h in htmls:
    text = h.read_text(encoding="utf-8")
    for href in re.findall(r'href="(/[^"#]*)"', text):
        rel = href[len(PREFIX):] if PREFIX and href.startswith(PREFIX + "/") else href
        target = OUT / rel.lstrip("/")
        if href.endswith("/"):
            target = target / "index.html"
        if not target.exists():
            errors.append(f"broken link {href} in {h.relative_to(OUT)}")
    for ld in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
        try:
            json.loads(ld)
        except Exception as e:
            errors.append(f"invalid JSON-LD in {h.relative_to(OUT)}: {e}")
    if "donation welcome" not in text.lower() and "ドネーション歓迎" not in text:
        errors.append(f"donation wording missing in {h.relative_to(OUT)}")

events = json.loads((ROOT / "data/events.json").read_text())["events"]
for e in events:
    for prefix in ["", "en/"]:
        if not (OUT / f"{prefix}events/{e['date']}/index.html").exists():
            errors.append(f"missing event page {prefix}{e['date']}")

if errors:
    print("\n".join(errors)); sys.exit(1)
print(f"OK: {len(htmls)} html files, {len(events)} events, no broken links, JSON-LD valid")
