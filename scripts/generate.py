#!/usr/bin/env python3
"""CONCRETE RESORT static site generator. Python stdlib only, no dependencies.
Reads data/events.json + site.config.json, writes docs/ (GitHub Pages source)."""
import base64
import hashlib
import html
import json
import re
import shutil
from urllib.parse import urlencode, urlparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
cfg = json.loads((ROOT / "site.config.json").read_text())
BASE = cfg["base_url"].rstrip("/")
# IndexNow key is public by design (hosted at /<key>.txt for ownership
# verification); it is not a credential. See scripts/indexnow_notify.py.
INDEXNOW_KEY = cfg.get("indexnow_key", "")
# Google Search Console ownership verification token; public by design
# (rendered as a meta tag in every page head). Managed in site.config.json
# so regeneration never drops it.
GOOGLE_SITE_VERIFICATION = cfg.get("google_site_verification", "")
PREFIX = urlparse(BASE).path.rstrip("/")  # subpath hosting (GitHub Pages project site)
data = json.loads((ROOT / "data/events.json").read_text())
# Brand music/style info is managed in one place (data/brand.json) and
# reflected into body text, meta, JSON-LD and llms.txt at generation time.
# Music keywords are representative of the brand overall, NOT a claim that
# every edition plays every genre; per-edition facts stay in events.json.
BRAND = json.loads((ROOT / "data/brand.json").read_text())
events = sorted(data["events"], key=lambda e: e["date"], reverse=True)
# Sitemap <lastmod>: real content dates only (Google ignores uniform/fake
# values). Archive pages were created at site launch and last substantively
# regenerated 2026-12-13 (llms.txt / structured-data expansion); editions
# added later carry "page_updated" in events.json (stamped by
# update_from_instagram.py on add/update).
ARCHIVE_LASTMOD = "2026-12-13"
_latest_ig = json.loads((ROOT / "data/latest_instagram.json").read_text()) \
    if (ROOT / "data/latest_instagram.json").exists() else {}
# Top / events index change whenever a new edition or Instagram post lands.
INDEX_LASTMOD = max([ARCHIVE_LASTMOD, _latest_ig.get("posted_on", "")]
                    + [e.get("page_updated", "") for e in events])

VENUE = {"name": "SHAKE&BAKE 3F", "address": "〒411-0855 静岡県三島市本町6-6 グリッドビル 3階",
         "address_en": "3rd floor, Grid Building, 6-6 Honcho, Mishima, Shizuoka 411-0855, Japan"}
IG = "https://www.instagram.com/concrete_resort/"
VENUE_IG = "https://www.instagram.com/shake_and_bake.open_air/"
WEEK_JA = ["月", "火", "水", "木", "金", "土", "日"]
WEEK_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
# From Google Maps > Share > Embed a map for SHAKE AND BAKE.
GOOGLE_MAP_EMBED = (
    "https://www.google.com/maps/embed?pb="
    "!1m18!1m12!1m3!1d3263.4807089495603!2d138.9130418!3d35.119675699999995"
    "!2m3!1f0!2f0!3f0!3m2!1i1024!2i768!4f13.1"
    "!3m3!1m2!1s0x60199146ed37e41f%3A0x67e349f125a2ecca"
    "!2zU0hBS0UgQU5EIEJBS0XvvIjjgrfjgqfjgqTjgq_jgqLjg7Pjg4njg5njgqTjgq_vvIk"
    "!5e0!3m2!1sja!2sjp!4v1797002541218!5m2!1sja!2sjp"
)

def esc(value):
    return html.escape(str(value), quote=True)

def iso(dt_date, hhmm):
    h, m = map(int, hhmm.split(":"))
    d = dt_date + timedelta(days=h // 24)
    return f"{d.isoformat()}T{h % 24:02d}:{m:02d}:00+09:00"

def disp_time(e):
    return f"{e['start']}–{e['end']}"

def guests_text(e, lang):
    parts = list(e.get("guests", []))
    if e.get("open_decks"):
        parts.append("Open Decks（飛び込みDJ歓迎）" if lang == "ja" else "Open Decks (anyone can play)")
    return " / ".join(parts)


def open_decks_row(e, lang):
    """Open-deck participants for one edition, from events.json
    "open_deck_djs" (Instagram handles, sourced from Stories mentions and
    the hosts' memory). The record is incomplete — people who played
    without being mentioned are missing — so the row says so, and the
    names deliberately stay out of structured data, meta descriptions
    and llms.txt, where they would read as a definitive lineup."""
    djs = e.get("open_deck_djs", [])
    if not djs:
        return None
    # "and more" carries the incompleteness; no separate note (user's call).
    label = "Open Decks出演" if lang == "ja" else "Open Decks"
    return (label, esc(" / ".join(djs) + " / and more"))


# Admission is per edition: events.json may carry price (yen; 0 = free),
# donation (bool) and price_note_ja/en. No price field means the admission
# for that edition is unknown and must not be stated as free. The basic
# rule is entrance free / donation welcome, but some editions are paid
# (stated on the flyer/caption), so brand-level copy says so.
def admission_sentence(e, lang, past=False):
    """One-sentence admission statement for an edition (meta/JSON-LD)."""
    price = e.get("price")
    note = e.get(f"price_note_{lang}", "")
    if lang == "ja":
        if price is None:
            text = "料金はInstagramでお知らせします。"
        elif price == 0:
            text = "エントランスフリー"
            if e.get("donation"):
                text += "、ドネーション歓迎"
            text += f"{'でした' if past else 'です'}。"
        else:
            text = f"入場料は¥{price:,}{'でした' if past else 'です'}。"
            if e.get("donation"):
                text += "ドネーション歓迎です。"
        if note:
            text += f"（{note}）"
        return text
    if price is None:
        text = "Admission is announced on Instagram."
    elif price == 0:
        text = "Free entry"
        if e.get("donation"):
            text += ", donations welcome"
        text += "."
    else:
        text = f"Entrance ¥{price:,}."
        if e.get("donation"):
            text += " Donations welcome."
    if note:
        text += f" ({note})"
    return text


def admission_label(e):
    """Short English admission label for the home hero (next edition)."""
    price = e.get("price")
    if price is None:
        return "Admission: check Instagram"
    if price == 0:
        return "Entrance Free / Donation Welcome" if e.get("donation") else "Entrance Free"
    label = f"Entrance ¥{price:,}"
    if e.get("price_note_en"):
        label += f" · {e['price_note_en']}"
    return label


def admission_row(e, lang):
    """Admission cell of the basic-info table for one edition (HTML)."""
    price = e.get("price")
    note = e.get(f"price_note_{lang}", "")
    drinks = translated(lang, "ドリンクはその都度払い（キャッシュオン）",
                        "Pay-as-you-go drinks (cash-on)")
    if price is None:
        main = translated(lang, "料金はInstagramでお知らせします",
                          "Admission announced on Instagram")
    elif price == 0:
        main = translated(lang, "エントランスフリー", "Entrance Free")
        if e.get("donation"):
            main += translated(lang, "／ドネーション歓迎", " / Donation Welcome")
    else:
        main = translated(lang, f"入場料 ¥{price:,}", f"Entrance ¥{price:,}")
        if e.get("donation"):
            main += translated(lang, "／ドネーション歓迎", " / Donation Welcome")
    if note:
        main += f"（{esc(note)}）" if lang == "ja" else f" ({esc(note)})"
    return f"{main}<br>{drinks}"

# --- Entity graph (Schema.org JSON-LD) -------------------------------------
# Persistent @ids so search engines / AI can treat CONCRETE RESORT as one
# brand entity across every page. The Organization is an event brand, not a
# venue: no BarOrPub / openingHours, so it is not mistaken for a permanent shop/bar.
ORG_ID = BASE + "/#organization"
WEBSITE_ID = BASE + "/#website"
VENUE_ID = BASE + "/#venue-shake-and-bake"
HOSTS = ["Nakkason", "Noby"]


def person_id(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        slug = "dj-" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return f"{BASE}/#person-{slug}"


def person_node(name):
    return {"@type": "Person", "@id": person_id(name), "name": name}


def organization_node(lang):
    return {
        "@type": "Organization", "@id": ORG_ID,
        "name": "CONCRETE RESORT", "alternateName": ["コンクリートリゾート", "コンクリ"],
        "url": BASE + "/", "sameAs": [IG, BASE + "/"], "foundingDate": "2024-11",
        "logo": BASE + "/assets/favicon.svg",
        "description": translated(
            lang,
            "静岡県三島市、SHAKE&BAKEの3階で月1回やっているDJイベントです。第3日曜日の昼下がり（15:00-21:00）、ソファに座ってゆっくり音楽とお酒を楽しむ時間です。かかる曲はその日のセレクター次第で、" + BRAND["music_examples_ja"] + "。2024年11月開始。予約不要、基本はエントランスフリー、ドネーション歓迎（回によって有料の場合あり）、ドリンクはその都度払いです。",
            "A monthly DJ event on the third floor of SHAKE&BAKE in Mishima, Shizuoka, Japan. Third Sunday afternoons, 15:00-21:00, since November 2024 — music, drinks, and a sofa to sink into. What plays depends on who's selecting: " + BRAND["music_examples_en"] + ". No reservation needed; usually free entrance with donations welcome (some editions are paid), pay-as-you-go drinks.",
        ),
        "areaServed": {"@type": "City", "name": "三島市",
                       "containedInPlace": {"@type": "AdministrativeArea", "name": "静岡県"}},
        # genre does not apply to Organization/MusicEvent in Schema.org
        # (it is for CreativeWork/BroadcastChannel/MusicGroup), so the
        # brand's musical tendency is expressed with knowsAbout (valid for
        # Organization) and keywords. Per-edition MusicEvents deliberately
        # carry no genre list, to avoid implying every genre is played
        # at every edition.
        "knowsAbout": BRAND["music_keywords"] + (BRAND["music_keywords_ja"] if lang == "ja" else []),
        "keywords": BRAND["style_keywords"] + (BRAND["style_keywords_ja"] if lang == "ja" else []),
        "member": [{"@id": person_id(h)} for h in HOSTS],
        "location": {"@id": VENUE_ID},
    }


def website_node(lang):
    return {
        "@type": "WebSite", "@id": WEBSITE_ID, "url": BASE + "/",
        "name": "CONCRETE RESORT", "alternateName": "コンクリートリゾート",
        "inLanguage": ["ja", "en"],
        "publisher": {"@id": ORG_ID}, "about": {"@id": ORG_ID},
        "keywords": BRAND["style_keywords"] + BRAND["music_keywords"],
    }


def venue_node(lang):
    # Coordinates are taken from the Google Maps embed for SHAKE AND BAKE
    # already used on the site (GOOGLE_MAP_EMBED below).
    return {
        "@type": "Place", "@id": VENUE_ID,
        "name": "SHAKE&BAKE",
        "alternateName": ["シェイクアンドベイク", "SHAKE AND BAKE", "SHAKE&BAKE 3F"],
        "description": translated(
            lang,
            "CONCRETE RESORTのイベント会場はグリッドビル3階です。お店は同じ建物の4階です。",
            "The CONCRETE RESORT event space is on the third floor of the Grid Building. The restaurant is on the fourth floor of the same building.",
        ),
        "sameAs": [VENUE_IG],
        "address": {"@type": "PostalAddress", "postalCode": "411-0855",
                    "addressRegion": "静岡県", "addressLocality": "三島市",
                    "streetAddress": "本町6-6 グリッドビル 3階", "addressCountry": "JP"},
        "geo": {"@type": "GeoCoordinates", "latitude": 35.1196757, "longitude": 138.9130418},
        "hasMap": "https://www.google.com/maps/search/?api=1&query=SHAKE+AND+BAKE%2C+Mishima%2C+Shizuoka&query_place_id=ChIJH-Q37UaRGWARyuyiJfFJ42c",
    }


def event_id(e):
    return f"{BASE}/events/{e['date']}/#event"


def event_jsonld(e, lang):
    """MusicEvent node plus its performer Person nodes (venue/org are in the
    page graph). Only facts present in events.json are emitted."""
    d = date.fromisoformat(e["date"])
    title = e.get("title", "CONCRETE RESORT")
    names = guests_text(e, lang)
    note = e.get(f"note_{lang}", "")
    past = e["date"] < TODAY.isoformat()
    if lang == "ja":
        desc = (f"{e['date']} {disp_time(e)}、三島・シェイクアンドベイク3階で"
                f"開催{'した' if past else 'する'}「{title}」{'の記録です' if past else 'です'}。")
        if names:
            desc += f"出演は{names}。"
        desc += admission_sentence(e, lang, past)
    else:
        desc = f"{title} at SHAKE&BAKE 3F, Mishima — {e['date']}, {disp_time(e)}."
        if names:
            desc += f" With {names}."
        desc += " " + admission_sentence(e, lang, past)
    if note:
        desc += (" " if lang == "en" else "") + note
    flyer = flyer_for(e)
    url = f"{BASE}{'/en' if lang == 'en' else ''}/events/{e['date']}/"
    node = {
        "@type": "MusicEvent", "@id": event_id(e),
        "name": title, "startDate": iso(d, e["start"]), "endDate": iso(d, e["end"]),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "description": desc, "url": url, "inLanguage": lang,
        **({"image": BASE + flyer} if flyer else {}),
        "location": {"@id": VENUE_ID},
        "organizer": {"@id": ORG_ID},
        # offers only when the edition's price is known; unknown admission
        # must not be published as 0 yen.
        **({"offers": {"@type": "Offer", "price": e["price"], "priceCurrency": "JPY",
                       "availability": "https://schema.org/InStock", "url": url,
                       "seller": {"@id": ORG_ID}},
            "isAccessibleForFree": e["price"] == 0} if e.get("price") is not None else {}),
        **({"sameAs": list(e["instagram"])} if e.get("instagram") else {}),
    }
    # Hosts perform at every edition; guests come from events.json only.
    # Host Person nodes are already in the page graph (see page()), so only
    # guest nodes are returned here. Dedupe when a host is also listed as
    # a guest (e.g. joint editions).
    guest_names = [g for g in e.get("guests", []) if g not in HOSTS]
    node["performer"] = [{"@id": person_id(n)} for n in HOSTS + guest_names]
    return [node] + [person_node(g) for g in guest_names]


# Flyer artwork is optional per edition: events.json carries the flyer path
# (assets/flyers/YYYY-MM-DD.svg, taken from that edition's Instagram post).
# Images are base64-embedded SVG text files because the GitHub connector's
# snapshot-push only accepts UTF-8 text, not binary WebP.
# Editions without a flyer field simply render without artwork.
JST = timezone(timedelta(hours=9))

def jst_date(instant):
    """Use one Japanese calendar date for the entire static build."""
    return instant.astimezone(JST).date()

TODAY = jst_date(datetime.now(timezone.utc))

def next_regular_date(today):
    """Third Sunday on or after today; this is a plan, not a confirmed edition."""
    first = today.replace(day=1)
    third = first + timedelta(days=(6 - first.weekday()) % 7 + 14)
    if third >= today:
        return third
    first = (first + timedelta(days=32)).replace(day=1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 14)

def planned_date_label(lang):
    d = next_regular_date(TODAY)
    label = (f"{d.year}年{d.month}月{d.day}日（日）予定" if lang == "ja"
             else f"{d.day} {d:%B %Y} (tentative)")
    return f'<time datetime="{d.isoformat()}">{label}</time>'



def translated(lang, ja, en):
    return ja if lang == "ja" else en


def localized(lang, path):
    return f"/en{path}" if lang == "en" else path


def direction():
    return '<span aria-hidden="true">↗</span>'


def action(url, label, extra=""):
    return f'<a class="action {extra}" href="{esc(url)}">{esc(label)} {direction()}</a>'


def issue_path(e, lang):
    return localized(lang, f"/events/{e['date']}/")


def flyer_for(e):
    rel = e.get("flyer")
    if rel and (ROOT / rel).is_file():
        return "/" + rel.lstrip("/")
    return None


def flyer_image(e, lang, eager=False):
    description = translated(lang, "開催フライヤー", "event flyer")
    loading = 'fetchpriority="high"' if eager else 'loading="lazy"'
    return (
        f'<img src="{flyer_for(e)}" width="{e.get("flyer_width", 800)}" height="{e.get("flyer_height", 1000)}" '
        f'alt="{esc(e["date"] + " CONCRETE RESORT " + description)}" '
        f'{loading} decoding="async">'
    )


def nav(lang, path, alt):
    items = [
        ("/", "Home"),
        ("/about/", "About"),
        ("/events/", "Archive"),
        ("/#faq", "FAQ"),
    ]
    links = []
    for relative, label in items:
        href = localized(lang, relative)
        current = ' aria-current="page"' if href == path else ""
        links.append(f'<a href="{href}"{current}>{label}</a>')
    other = "en" if lang == "ja" else "ja"
    other_label = "EN" if lang == "ja" else "日本語"
    other_name = "English" if lang == "ja" else "日本語"
    return f"""<a class="skip" href="#main">{translated(lang, "本文へ移動", "Skip to content")}</a>
<header class="site-head"><div class="shell site-head-inner">
<a class="brand" href="{localized(lang, "/")}" aria-label="CONCRETE RESORT">{'CONCRETE<br>RESORT'}</a>
<nav aria-label="{translated(lang, "メインナビゲーション", "Main navigation")}">
{''.join(links)}
<a class="language" href="{alt}" hreflang="{other}" lang="{other}" aria-label="{other_name}">{other_label}</a>
</nav>
</div></header>"""


def footer(lang):
    return f"""<footer class="site-footer"><div class="shell">
<div class="footer-top">
<a class="footer-brand" href="{localized(lang, "/")}">CONCRETE RESORT</a>
<div class="footer-links">
<a href="{IG}">Instagram {direction()}</a>
<a href="{VENUE_IG}">SHAKE&amp;BAKE {direction()}</a>
</div></div>
</div></footer>"""


def breadcrumb_node(lang, path, trail):
    return {
        "@type": "BreadcrumbList", "@id": BASE + path + "#breadcrumb",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": BASE + url}
            for i, (name, url) in enumerate(trail)
        ],
    }


def default_trail(lang, path):
    home = ("CONCRETE RESORT", localized(lang, "/"))
    if path in ("/", "/en/"):
        return [home]
    if path.endswith("/about/"):
        return [home, (translated(lang, "CONCRETE RESORTとは", "About"), path)]
    if path.endswith("/events/"):
        return [home, (translated(lang, "開催アーカイブ", "Archive"), path)]
    return [home]


def breadcrumb_html(lang, trail):
    """Visible breadcrumb matching the BreadcrumbList JSON-LD trail.
    Skipped on the home page (single-item trail)."""
    if len(trail) < 2:
        return ""
    items = []
    for i, (name, url) in enumerate(trail):
        if i == len(trail) - 1:
            items.append(f'<li><span aria-current="page">{esc(name)}</span></li>')
        else:
            items.append(f'<li><a href="{esc(url)}">{esc(name)}</a></li>')
    label = translated(lang, "パンくずリスト", "Breadcrumb")
    return (f'<nav class="breadcrumb" aria-label="{label}"><div class="shell">'
            f'<ol>{"".join(items)}</ol></div></nav>')


def page(lang, path, title, desc, body, jsonld=None, og_image=None,
         page_type="WebPage", trail=None):
    alt = path[3:] if lang == "en" else "/en" + path
    lang_switch = localized("en" if lang == "ja" else "ja", "/") if path == "/404.html" else alt
    trail = trail or default_trail(lang, path)
    body = (nav(lang, path, lang_switch)
            + f'<main id="main">{breadcrumb_html(lang, trail)}{body}</main>'
            + footer(lang))
    if PREFIX:
        body = body.replace('href="/', f'href="{PREFIX}/').replace('src="/', f'src="{PREFIX}/')
    # Every page carries the same entity graph (WebSite / Organization /
    # venue Place / host Persons) plus this page's WebPage + BreadcrumbList,
    # so the brand entity is consistent site-wide.
    extra = []
    if jsonld:
        extra = jsonld if isinstance(jsonld, list) else [jsonld]
    webpage = {
        "@type": page_type, "@id": BASE + path + "#webpage",
        "url": BASE + path, "name": title, "description": desc,
        "inLanguage": lang, "isPartOf": {"@id": WEBSITE_ID},
        "about": {"@id": ORG_ID},
        "breadcrumb": {"@id": BASE + path + "#breadcrumb"},
    }
    if og_image:
        webpage["primaryImageOfPage"] = {"@type": "ImageObject", "url": BASE + og_image}
    graph = [website_node(lang), organization_node(lang), venue_node(lang)]
    graph += [person_node(h) for h in HOSTS]
    graph += [webpage, breadcrumb_node(lang, path, trail or default_trail(lang, path))]
    graph += extra
    payload = json.dumps({"@context": "https://schema.org", "@graph": graph},
                         ensure_ascii=False).replace("<", r"\u003c")
    ld = f'<script type="application/ld+json">{payload}</script>'
    og_img = ""
    if og_image:
        og_img = (f'<meta property="og:image" content="{BASE}{og_image}">\n'
                  f'<meta name="twitter:card" content="summary_large_image">\n'
                  f'<meta name="twitter:image" content="{BASE}{og_image}">')
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{f'<meta name="google-site-verification" content="{esc(GOOGLE_SITE_VERIFICATION)}">' if GOOGLE_SITE_VERIFICATION else ''}
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{BASE}{path}">
<link rel="alternate" hreflang="ja" href="{BASE}{path if lang == 'ja' else alt}">
<link rel="alternate" hreflang="en" href="{BASE}{path if lang == 'en' else alt}">
<link rel="alternate" hreflang="x-default" href="{BASE}{path if lang == 'ja' else alt}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="CONCRETE RESORT">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{BASE}{path}">
<meta property="og:locale" content="{'ja_JP' if lang == 'ja' else 'en_US'}">
{og_img}
<link rel="icon" href="{PREFIX}/favicon.png" type="image/png" sizes="512x512">
<link rel="apple-touch-icon" href="{PREFIX}/apple-touch-icon.png">
<link rel="icon" href="{PREFIX}/assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="{PREFIX}/assets/barlow-condensed-bold.woff" as="font" type="font/woff" crossorigin>
<link rel="stylesheet" href="{PREFIX}/assets/site.css">
{ld}
</head>
<body>
{body}
</body>
</html>
"""


def date_label(e, lang):
    day = date.fromisoformat(e["date"])
    weekday = (WEEK_JA if lang == "ja" else WEEK_EN)[day.weekday()]
    return f'<time datetime="{day}">{day:%Y.%m.%d}</time> <span>{weekday}</span>'


def next_section(lang, upcoming):
    label = translated(lang, "次回", "Next event")
    if upcoming:
        date_display = date_label(upcoming, lang)
        description = f'{disp_time(upcoming)} · SHAKE&amp;BAKE 3F'
        call = action(issue_path(upcoming, lang), translated(lang, "開催詳細", "Event details"))
    else:
        date_display = planned_date_label(lang)
        description = translated(lang, "通常は毎月第3日曜。正式な告知はInstagramで。", "Usually the third Sunday. Check Instagram for confirmation.")
        call = action(IG, "Instagram")
    return f"""<section class="next-slot" aria-labelledby="next-heading">
<h2 id="next-heading" class="label">{label}</h2>
<p class="next-title">{date_display}</p>
<p class="next-time">{description}</p>
{call}
</section>"""


def poster(e, lang, hero=False):
    title = translated(lang, "フライヤーを見る", "View this edition")
    cls = "poster hero-poster" if hero else "poster"
    return f"""<figure class="{cls}">
<a class="poster-art" href="{issue_path(e, lang)}">{flyer_image(e, lang, eager=hero)}</a>
<figcaption><time datetime="{e['date']}">{e['date'].replace('-', '.')}</time>
<a href="{issue_path(e, lang)}">{title} {direction()}</a></figcaption>
</figure>"""


def instagram_hero(lang):
    manifest = ROOT / "data/latest_instagram.json"
    if not manifest.is_file():
        return ""
    post = json.loads(manifest.read_text(encoding="utf-8"))
    image = post["image"]
    url = esc(post["url"])
    label = translated(lang, "Instagramの最新投稿", "Latest Instagram post")
    alt = esc(translated(lang, "CONCRETE RESORTのInstagram投稿画像", "CONCRETE RESORT Instagram post image"))
    link = translated(lang, "Instagramで投稿を見る", "View post on Instagram")
    return f"""<figure class="poster hero-poster" aria-label="{label}">
<a class="poster-art" href="{url}"><img src="/{esc(image)}" alt="{alt}"
 width="{post['width']}" height="{post['height']}" fetchpriority="high" decoding="async"></a>
<figcaption><a href="{url}">{link} {direction()}</a></figcaption>
</figure>"""


def heading(label, title):
    return f'<div class="section-head"><p class="label">{label}</p><h2>{title}</h2></div>'


def archive_rows(past, lang):
    rows = []
    for e in past:
        names = guests_text(e, lang)
        title = e.get("title") or names or "CONCRETE RESORT"
        lineup = f'<span class="row-lineup">{esc(names)}</span>' if names and names != title else ""
        rows.append(f"""<li><a class="event-row" href="{issue_path(e, lang)}">
<span class="row-date">{date_label(e, lang)}</span>
<span class="row-title"><strong>{esc(title)}</strong>{lineup}</span>
<span class="row-time">{disp_time(e)}</span>{direction()}</a></li>""")
    return '<ul class="event-list">' + "\n".join(rows) + "</ul>"


def table(rows):
    return '<table>' + "".join(f'<tr><th scope="row">{k}</th><td>{v}</td></tr>' for k, v in rows) + '</table>'


def visit_rows(lang, event=None):
    ja = lang == "ja"
    place = "SHAKE&amp;BAKE 3F<br>" + VENUE["address" if ja else "address_en"]
    walk = translated(lang, "三島広小路駅から徒歩約4分（伊豆箱根鉄道駿豆線）", "About 4 minutes on foot from Mishima-Hirokoji Station (Izuhakone Railway Sunzu Line)")
    regular = translated(lang, "原則 毎月第3日曜日 15:00–21:00", "Usually on the third Sunday of every month, 15:00–21:00")
    # Event pages show that edition's admission; brand-level tables
    # (home/about) state the basic rule with the paid-edition exception.
    price = admission_row(event, lang) if event else translated(
        lang,
        "基本はエントランスフリー／ドネーション歓迎。回によって有料のときがあります<br>ドリンクはその都度払い（キャッシュオン）",
        "Usually entrance free / donation welcome; some editions are paid<br>Pay-as-you-go drinks (cash-on)",
    )
    return [
        (translated(lang, "開催", "When"), f'{date_label(event, lang)} · {disp_time(event)}' if event else regular),
        (translated(lang, "会場", "Venue"), place),
        (translated(lang, "アクセス", "Getting here"), walk),
        (translated(lang, "料金", "Admission"), price),
        (translated(lang, "予約", "Reservation"), translated(lang, "不要", "Not required")),
        (translated(lang, "ホスト", "Hosts"), "Nakkason / Noby"),
    ]


def room_photo(lang):
    desc = translated(lang, "SHAKE&BAKE 3Fのソファ席", "Sofas at SHAKE&BAKE 3F")
    credit = translated(lang, "2025年3月の公式フライヤーより", "From the March 2025 event flyer")
    return f"""<figure class="room-photo">
<img src="/assets/room.webp" alt="{esc(desc)}" width="1009" height="257" loading="lazy" decoding="async">
<figcaption><span>SHAKE&amp;BAKE 3F</span><a href="https://www.instagram.com/p/DGZwfNvJDf9/">{credit} {direction()}</a></figcaption>
</figure>"""


def venue_map(lang):
    coordinates = "35.1195778,138.9130616"
    apple = "https://maps.apple.com/directions?" + urlencode({
        "destination": coordinates, "mode": "walking",
    })
    google = "https://www.google.com/maps/dir/?" + urlencode({
        "api": 1, "destination": "SHAKE AND BAKE, Mishima, Shizuoka",
        "destination_place_id": "ChIJH-Q37UaRGWARyuyiJfFJ42c", "travelmode": "walking",
    })
    caption = translated(lang, "三島広小路駅から徒歩約4分。お店はグリッドビルの4階、イベント会場は3階です。",
                         "About a four-minute walk from Mishima-Hirokoji Station. The restaurant is on the fourth floor of the Grid Building; the event space is on the third floor.")
    title = translated(lang, "SHAKE&BAKE 3F 周辺の地図", "Map of the area around SHAKE&BAKE 3F")
    directions = translated(lang, "地図アプリで徒歩ルートを開く", "Open walking directions")
    credit = translated(lang, "国土地理院の淡色地図を加工", "Adapted from the GSI pale map")
    return f"""<figure class="venue-map">
<iframe class="venue-google-map" src="{esc(GOOGLE_MAP_EMBED)}" title="{esc(title)}"
loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe>
<noscript>
<style>.venue-google-map {{ display: none; }}</style>
<div class="venue-map-image">
<img src="/assets/venue-map.webp" width="756" height="332" alt="{esc(title)}" loading="lazy" decoding="async">
<span class="venue-pin" aria-hidden="true"><span>SHAKE&amp;BAKE 3F</span></span>
</div>
<small class="venue-map-credit"><a href="https://maps.gsi.go.jp/development/">{credit}</a></small>
</noscript>
<figcaption>{caption}</figcaption>
</figure>
<div class="map-links" role="group" aria-label="{directions}">
{action(apple, translated(lang, "Appleマップ", "Apple Maps"))}
{action(google, translated(lang, "Googleマップ", "Google Maps"))}
</div>"""


DRINKS = (
    ("ビール", "Beer", (
        ("ハートランド（瓶）", "Heartland (bottle)", 700),
        ("サッポロ赤星（中瓶）", "Sapporo Akaboshi (medium bottle)", 1000),
        ("ノンアルコールビール", "Non-alcoholic beer", 600),
    )),
    ("サワー・ハイボールほか", "Sours, highballs and cocktails", (
        ("あらごしみかん", "Aragoshi mandarin liqueur", 600),
        ("あらごしユズ", "Aragoshi yuzu liqueur", 600),
        ("レモンサワー", "Lemon sour", 600),
        ("グレープフルーツサワー", "Grapefruit sour", 600),
        ("パインサワー", "Pineapple sour", 600),
        ("カシスソーダ", "Cassis and soda", 600),
        ("ラムコーク", "Rum and cola", 600),
        ("ラムトニック", "Rum and tonic", 600),
        ("コアントロートニック", "Cointreau and tonic", 600),
        ("角ハイボール", "Suntory Kaku highball", 600),
        ("コークハイ", "Whisky and cola", 700),
        ("ジンジャーハイ", "Whisky and ginger ale", 700),
    )),
    ("焼酎", "Shochu", (
        ("ウーロンハイ", "Shochu with oolong tea", 500),
        ("ジャスミンハイ", "Shochu with jasmine tea", 500),
        ("緑茶ハイ", "Shochu with green tea", 500),
        ("黒霧島", "Kuro Kirishima", 500),
        ("鳥飼", "Torikai", 800),
    )),
    ("テキーラ 1800（シルバー・クエルボ）", "1800 tequila (Cuervo Silver)", (
        ("小", "Small", 500),
        ("大", "Large", 1000),
    )),
)


def drinks_menu(lang):
    title = translated(lang, "ドリンクメニュー", "Drinks menu")
    note = translated(lang, "税込です。ドリンクはその都度払いでお願いします。",
                      "Prices include tax. Drinks are pay-as-you-go.")
    photo = translated(lang, "黒板メニューの写真", "Photo of the drinks chalkboard")
    full = translated(lang, "写真を拡大", "Open full-size photo")
    groups = []
    for i, (ja, en, drinks) in enumerate(DRINKS):
        rows = "".join(
            f'<div><dt>{esc(translated(lang, drink_ja, drink_en))}</dt><dd>¥{price:,}</dd></div>'
            for drink_ja, drink_en, price in drinks
        )
        expanded = " open" if i == 0 else ""
        groups.append(f"""<details class="drink-group"{expanded}>
<summary>{esc(translated(lang, ja, en))}</summary><dl>{rows}</dl>
</details>""")
    return f"""<section id="menu" class="menu-section">
<div class="section-head"><h2>{title}</h2></div>
<p class="note">{note}</p>
<div class="menu-grid">
<div class="drink-list">{''.join(groups)}</div>
<figure class="menu-board">
<a href="/assets/drinks-board.webp" aria-label="{full}"><img src="/assets/drinks-board.webp"
width="1152" height="1536" alt="{photo}" loading="lazy" decoding="async"></a>
<figcaption><a href="/assets/drinks-board.webp">{full} {direction()}</a></figcaption>
</figure>
</div></section>"""


def home_page(lang):
    ja = lang == "ja"
    title = translated(lang, "CONCRETE RESORT | 三島・SHAKE&BAKE 3FのDJイベント",
                       "CONCRETE RESORT | DJ event at SHAKE&BAKE 3F, Mishima")
    desc = translated(
        lang,
        "三島・SHAKE&BAKE 3階で月1回開いているDJイベント「CONCRETE RESORT（コンクリートリゾート）」。第3日曜日の昼下がり、ソファに座ってゆっくり音楽とお酒を楽しむ時間です。和モノ、ソウル、レゲエなど、かかる曲はその日のセレクター次第。予約不要、基本はエントランスフリー、ドネーション歓迎（回によって有料の場合あり）。",
        "CONCRETE RESORT is a monthly DJ event on the third floor of SHAKE&BAKE in Mishima, Shizuoka. Third Sunday afternoons, 15:00–21:00 — music, drinks, and a sofa to sink into. No reservation; usually free entry, donations welcome (some editions are paid).",
    )
    faq = home_faq(lang)
    jsonld = {"@type": "FAQPage", "@id": BASE + localized(lang, "/") + "#faq",
              "isPartOf": {"@id": WEBSITE_ID}, "about": {"@id": ORG_ID},
              "mainEntity": [
                  {"@type": "Question", "name": q,
                   "acceptedAnswer": {"@type": "Answer", "text": a}}
                  for q, a in faq]}
    past = [e for e in events if e["date"] < TODAY.isoformat()]
    upcoming = next((e for e in reversed(events) if e["date"] >= TODAY.isoformat()), None)
    # Hero artwork: the next edition's flyer when one is announced, so the
    # top image never contradicts the "next event" slot; otherwise the
    # latest Instagram post.
    hero = poster(upcoming, lang, hero=True) if upcoming and flyer_for(upcoming) else instagram_hero(lang)
    archive_link = action(localized(lang, "/events/"), translated(lang, "開催一覧へ", "Full archive"))
    about_link = action(localized(lang, "/about/"), translated(lang, "CONCRETE RESORTについて", "About CONCRETE RESORT"))
    menu_link = action(localized(lang, "/about/#menu"), translated(lang, "ドリンクメニュー", "Drinks menu"))
    tagline = translated(lang, "ソファでのんびりお酒を飲むDJイベント",
                         "A relaxed hangout at SHAKE&amp;BAKE 3F, lounging on the sofa with some BGM.")
    intro = translated(
        lang,
        "三島のシェイクアンドベイク3階で、月1回やっているDJイベントです。和モノ、シティ・ポップ、ソウル、ディスコ、レゲエ。その日のセレクター次第で、かかる曲はだいぶ変わります。ふらっと一杯だけでも、ソファでゆっくり過ごすのも大歓迎。ホストはNakkasonとNoby、ゲストを呼ぶ回や、飛び込みでDJできるオープンデッキの回もあります。",
        "Once a month, upstairs at SHAKE&amp;BAKE in Mishima. What plays depends on who's selecting — Japanese music, city pop, soul, disco, reggae, whatever they bring. Come by for one drink, or stay on the sofa all afternoon. Hosted by Nakkason and Noby, with guest selectors some months, and open decks — where anyone can step up and play — on others.",
    )
    archive = heading("Archive", translated(lang, "これまでの記録", "Past editions"))
    visit = heading("Visit", translated(lang, "会場とアクセス", "Venue &amp; access"))
    questions = heading("FAQ", translated(lang, "よくある質問", "Good to know"))
    faq_html = "".join(f"<div><dt>{esc(q)}</dt><dd>{esc(a)}</dd></div>" for q, a in faq)
    body = f"""<section class="hero"><div class="shell hero-grid{' has-poster' if hero else ''}">
<div class="hero-copy">
<p class="label hero-place">Mishima, Shizuoka · SHAKE&amp;BAKE 3F</p>
<h1 class="wordmark" lang="en">CONCRETE <span>RESORT</span></h1>
<p class="tagline">{tagline}</p>
<p class="admission" lang="en">{esc(admission_label(upcoming)) if upcoming else "Entrance Free / Donation Welcome"}</p>
</div>
{next_section(lang, upcoming)}
{hero}
</div></section>
<section id="access" class="visit-section"><div class="shell visit-grid">
<div>{visit}<p class="intro">{intro}</p><div class="visit-links">{about_link}{menu_link}</div>{room_photo(lang)}</div>
<div>{venue_map(lang)}{table(visit_rows(lang))}</div>
</div></section>
<section class="shell archive-section">
<div class="section-bar">{archive}{archive_link}</div>
{archive_rows(past[:5], lang)}
</section>
<section id="faq" class="shell faq-section">
{questions}<dl class="faq">{faq_html}</dl>
</section>"""
    return page(lang, localized(lang, "/"), title, desc, body, jsonld,
                og_image=flyer_for(events[0]) if events else None)


def page_intro(title, subtitle, label=""):
    return f"""<header class="page-intro"><div class="shell">
{f'<p class="label">{label}</p>' if label else ''}
<h1>{title}</h1><p class="intro-subtitle">{subtitle}</p>
</div></header>"""


def events_index(lang):
    title = translated(lang, "開催アーカイブ | CONCRETE RESORT", "Archive | CONCRETE RESORT")
    desc = translated(lang, "CONCRETE RESORTのこれまでの開催記録です。三島・SHAKE&BAKE 3階で月1回、第3日曜日の昼下がりにやっています。基本はエントランスフリー、ドネーション歓迎（回によって有料の場合あり）。",
                      "Past editions of CONCRETE RESORT at SHAKE&BAKE 3F, Mishima. Once a month on third Sunday afternoons, 15:00-21:00. Usually free entry, donations welcome (some editions are paid).")
    past = [e for e in events if e["date"] < TODAY.isoformat()]
    upcoming = [e for e in events if e["date"] >= TODAY.isoformat()]
    illustrated = [e for e in past if flyer_for(e)]
    group = ""
    if upcoming:
        group = heading("Upcoming", translated(lang, "今後の開催", "Upcoming dates")) + archive_rows(upcoming, lang)
    else:
        group = next_section(lang, None)
    years = sorted({e["date"][:4] for e in past}, reverse=True)
    for year in years:
        group += f'<section class="year"><h2>{year}</h2>{archive_rows([e for e in past if e["date"].startswith(year)], lang)}</section>'
    gallery = ""
    if illustrated:
        gallery = (
            '<section class="print-section"><div class="shell">'
            + heading("Print archive", translated(lang, "フライヤー", "Flyers"))
            + '<div class="print-grid">' + "".join(poster(e, lang) for e in illustrated)
            + "</div></div></section>"
        )
    subtitle = translated(lang, "深夜にはじまり、日曜の午後へ。2024年11月からの開催記録。", "From late nights to Sunday afternoons. The archive begins in November 2024.")
    regular = translated(lang, "基本はエントランスフリー／ドネーション歓迎。回によって有料のときがあります",
                         "Usually entrance free / donation welcome; some editions are paid")
    archive_label = translated(lang, "これまでの記録", "Archive")
    body = page_intro(archive_label, subtitle)
    body += f'<div class="shell archive-index">{group}<p class="note">{regular}</p></div>{gallery}'
    item_list = {"@type": "ItemList", "@id": BASE + localized(lang, "/events/") + "#archive",
                 "name": title, "numberOfItems": len(events),
                 "itemListElement": [
                     {"@type": "ListItem", "position": i + 1,
                      "name": f"{e.get('title', 'CONCRETE RESORT')} {e['date']}",
                      "url": BASE + issue_path(e, lang), "item": {"@id": event_id(e)}}
                     for i, e in enumerate(events)]}
    return page(lang, localized(lang, "/events/"), title, desc, body, item_list,
                og_image=flyer_for(events[0]) if events else None,
                page_type="CollectionPage")


def about_page(lang):
    title = translated(lang, "CONCRETE RESORTとは | 三島・SHAKE&BAKE 3FのDJイベント",
                       "About | CONCRETE RESORT, Mishima")
    desc = translated(
        lang,
        "CONCRETE RESORT（コンクリートリゾート）について。2024年11月から、三島・SHAKE&BAKE 3階で月1回やっているDJイベントです。第3日曜日の昼下がり、ホストはNakkasonとNoby。基本はエントランスフリー、ドネーション歓迎（回によって有料の場合あり）。",
        "About CONCRETE RESORT — a monthly DJ event on the third floor of SHAKE&BAKE in Mishima since November 2024. Third Sunday afternoons, hosted by Nakkason and Noby. Usually free entry, donations welcome (some editions are paid).",
    )
    lead = translated(lang, "選曲を聴きながら、お酒やコーヒーを。", "A place to sit, listen and have a drink.")
    intro = translated(
        lang,
        "CONCRETE RESORT（コンクリートリゾート）は、三島のシェイクアンドベイク3階で月1回やっているDJイベントです。コンクリと呼んでます。踊ってもいいし、ソファに座ってお酒やコーヒーを飲みながら、ゆっくり音楽を聴いてもらえたら嬉しいです。日曜の昼下がり、ふらっと一杯どうぞ。",
        "CONCRETE RESORT happens once a month on the third floor of SHAKE&amp;BAKE in Mishima. Dance if you feel like it, or just sit on the sofa with a drink or coffee and listen. Sunday afternoon, one drink, no plan needed.",
    )
    decks = translated(
        lang,
        "ホストはNakkasonとNoby。ゲストをお呼びする回もあれば、オープンデッキで飛び込み歓迎の回もあります。オープンデッキのときは、レコードでもPCでも持ち込んで、何かかけてください。はげしすぎない曲が合うかも。",
        "Hosted by Nakkason and Noby. Some months we invite guests; some months it's open decks — bring records or a laptop and play something. Nothing too intense fits best.",
    )
    history = [
        (translated(lang, "2024年11月", "Nov 2024"), translated(lang, "シェイクアンドベイク3階を知ってもらうために始めた、深夜の定期営業イベントでした。", "Started late at night, to get people up to SHAKE&amp;BAKE’s third floor.")),
        (translated(lang, "2025年11月", "Nov 2025"), translated(lang, "お昼オープンの回をやってみました。", "Tried a daytime edition.")),
        (translated(lang, "2026年1月", "Jan 2026"), translated(lang, "お昼開催（15:00–21:00）に変わりました。", "Moved to the daytime (15:00–21:00).")),
        (translated(lang, "2026年3月", "Mar 2026"), translated(lang, "第3日曜日の開催になりました。", "Settled into the third Sunday of the month.")),
    ]
    specials = translated(lang, "三嶋大祭りの夜にやったり、他のイベントと合同でやったりすることもあります。", "Some editions run at night for the Mishima Grand Festival, or together with other events.")
    about_title = translated(lang, "三島、本町の3階", "Upstairs in Mishima")
    about = heading("About", translated(lang, "ソファと選曲", "The room and the music"))
    timeline = heading("History", translated(lang, "深夜から日曜の午後へ", "From late nights to Sundays"))
    visit = heading("Visit", translated(lang, "会場とアクセス", "Venue &amp; access"))
    archive_url = localized(lang, "/events/")
    archive_label = translated(lang, "開催アーカイブ", "Event archive")
    body = page_intro(about_title, lead, "Mishima, Shizuoka")
    body += f"""<div class="shell about-body">
<section class="about-concept"><div>{about}<p>{intro}</p><p>{esc(BRAND["music_paragraph_" + lang])}</p><p>{decks}</p></div>{room_photo(lang)}</section>
<section class="split-section">{timeline}<div>{table(history)}<p>{specials}</p>{action(archive_url, archive_label)}</div></section>
<section id="access" class="split-section">{visit}<div>{venue_map(lang)}{table(visit_rows(lang))}</div></section>
{drinks_menu(lang)}
</div>"""
    return page(lang, localized(lang, "/about/"), title, desc, body,
                og_image="/assets/room.webp", page_type="AboutPage")


def event_nav(e, lang):
    """Previous / next edition links so event pages are not dead ends.
    The next link is labelled 次回開催 / Next event when it points at the
    upcoming edition from a past one."""
    chronological = list(reversed(events))
    index = next(i for i, item in enumerate(chronological) if item["date"] == e["date"])
    links = []
    if index > 0:
        prev = chronological[index - 1]
        label = translated(lang, "前の回", "Previous edition")
        links.append(f'<a class="event-nav-link prev" href="{issue_path(prev, lang)}">'
                     f'<span aria-hidden="true">←</span> {label} '
                     f'<time datetime="{prev["date"]}">{prev["date"].replace("-", ".")}</time></a>')
    if index < len(chronological) - 1:
        nxt = chronological[index + 1]
        is_next_event = e["date"] < TODAY.isoformat() <= nxt["date"]
        label = translated(lang, "次回開催" if is_next_event else "次の回",
                           "Next event" if is_next_event else "Next edition")
        links.append(f'<a class="event-nav-link next" href="{issue_path(nxt, lang)}">'
                     f'{label} <time datetime="{nxt["date"]}">{nxt["date"].replace("-", ".")}</time> '
                     f'<span aria-hidden="true">→</span></a>')
    archive_label = translated(lang, "アーカイブへ戻る", "Back to archive")
    links.append(f'<a class="event-nav-link archive" href="{localized(lang, "/events/")}">'
                 f'{archive_label} {direction()}</a>')
    aria = translated(lang, "前後の開催回", "Other editions")
    return f'<nav class="shell event-nav" aria-label="{aria}">{"".join(links)}</nav>'


def event_page(e, lang):
    day = e["date"]
    title = e.get("title", "CONCRETE RESORT")
    note = e.get(f"note_{lang}", "")
    names = guests_text(e, lang)
    subtitle = f'{date_label(e, lang)} · {disp_time(e)} · SHAKE&amp;BAKE 3F'
    past = day < TODAY.isoformat()
    desc = translated(
        lang,
        f"{day} {disp_time(e)}、三島・シェイクアンドベイク3階で開催{'した' if past else 'する'}「{title}」{'の記録です' if past else 'です'}。"
        + (f"出演は{names}。" if names else "")
        + admission_sentence(e, lang, past),
        f"{title} at SHAKE&BAKE 3F, Mishima — {day}, {disp_time(e)}."
        + (f" With {names}." if names else "")
        + " " + admission_sentence(e, lang, past),
    )
    body = page_intro(esc(title), subtitle)
    details = visit_rows(lang, e)
    if names:
        details.insert(-1, (translated(lang, "出演", "Lineup"), esc(names)))
    open_decks = open_decks_row(e, lang)
    if open_decks:
        details.insert(-1, open_decks)
    timetable = ""
    if e.get("timetable"):
        timetable = heading("Timetable", translated(lang, "タイムテーブル", "Set times"))
        timetable += table((esc(time), esc(name)) for time, name in e["timetable"])
    original_links = []
    for i, url in enumerate(e["instagram"], 1):
        label = translated(lang, "Instagram告知", "Instagram announcement")
        if len(e["instagram"]) > 1:
            label += f" {i}"
        original_links.append(action(url, label))
    art = ""
    if flyer_for(e):
        art = f'<figure class="detail-poster">{flyer_image(e, lang, eager=True)}</figure>'
    section = heading("Event info", translated(lang, "開催情報", "Event details"))
    content = f"""<div>
{section}
{f'<p class="event-note">{esc(note)}</p>' if note else ''}
{table(details)}
{timetable}
<div class="event-actions">{''.join(original_links)}</div>
</div>"""
    body += f'<div class="shell detail-body{" has-art" if art else ""}">{content}{art}</div>'
    body += event_nav(e, lang)
    trail = [("CONCRETE RESORT", localized(lang, "/")),
             (translated(lang, "開催アーカイブ", "Archive"), localized(lang, "/events/")),
             (f"{title} {day}", issue_path(e, lang))]
    return page(lang, issue_path(e, lang), f"{title} {day} | CONCRETE RESORT", desc, body,
                event_jsonld(e, lang), og_image=flyer_for(e), trail=trail)


def home_faq(lang):
    if lang == "ja":
        return [
            ("CONCRETE RESORTはいつ開催されますか？", "いつもは第3日曜日の15:00–21:00です。特別回や変更があるときはInstagram（@concrete_resort）でお知らせします。"),
            ("予約は必要ですか？料金はいくらですか？", "予約はいりません。基本は入場無料で、ドネーション歓迎。回によって有料のときは、Instagramでお知らせします。ドリンクはその都度払いです。"),
            ("会場はどこですか？", "シェイクアンドベイク（SHAKE&BAKE）の3階です。お店は同じグリッドビルの4階で、イベント会場は3階です。静岡県三島市本町6-6、グリッドビル3階。三島広小路駅から歩いて4分くらいです。"),
            ("一人でも行けますか？", "もちろん。ソファに座って一杯、くらいの感じなので、一人でふらっと寄ってもらえたら嬉しいです。"),
            ("DJとして参加できますか？", "オープンデッキの回は、場の雰囲気に合いそうなら、来た人がその場でDJできます。レコードでもPCでも持ち込んで、何かかけてください。"),
        ]
    return [
        ("When is CONCRETE RESORT held?", "Usually the third Sunday of the month, 15:00–21:00. Special editions and changes are announced on Instagram (@concrete_resort)."),
        ("Do I need a reservation? How much does it cost?", "No reservation needed. Entry is usually free, donations welcome; when an edition is paid, we announce it on Instagram. Drinks are pay-as-you-go."),
        ("Where is the venue?", "SHAKE&BAKE, on the 3rd floor of the Grid Building, 6-6 Honcho, Mishima, Shizuoka. The restaurant is on the 4th floor of the same building; the event space is on the 3rd floor. About a 4-minute walk from Mishima-Hirokoji Station (Izuhakone Railway Sunzu Line)."),
        ("Can I come alone?", "Of course. Grab a seat on the sofa and a drink — plenty of people come on their own."),
        ("Can I DJ?", "On open-decks dates, anyone who shows up can play, as long as it fits the mood of the room — just bring records or a laptop."),
    ]


def write(path, content):
    p = OUT / path.lstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    # Favicon PNGs: Google Search does not accept SVG favicons, so decode the
    # PNG embedded in assets/favicon.svg (base64, like the flyer SVGs, because
    # the GitHub snapshot push is text-only) and write real PNG files.
    _svg = (ROOT / "assets" / "favicon.svg").read_text(encoding="utf-8")
    _png = base64.b64decode(re.search(r"data:image/png;base64,([A-Za-z0-9+/=]+)", _svg).group(1))
    (OUT / "favicon.png").write_bytes(_png)
    (OUT / "apple-touch-icon.png").write_bytes(_png)
    urls = [("/", INDEX_LASTMOD), ("/en/", INDEX_LASTMOD),
            ("/about/", ARCHIVE_LASTMOD), ("/en/about/", ARCHIVE_LASTMOD),
            ("/events/", INDEX_LASTMOD), ("/en/events/", INDEX_LASTMOD)]
    write("index.html", home_page("ja"))
    write("en/index.html", home_page("en"))
    write("about/index.html", about_page("ja"))
    write("en/about/index.html", about_page("en"))
    write("events/index.html", events_index("ja"))
    write("en/events/index.html", events_index("en"))
    for e in events:
        write(f"events/{e['date']}/index.html", event_page(e, "ja"))
        write(f"en/events/{e['date']}/index.html", event_page(e, "en"))
        urls += [(f"/events/{e['date']}/", e.get("page_updated", ARCHIVE_LASTMOD)),
                 (f"/en/events/{e['date']}/", e.get("page_updated", ARCHIVE_LASTMOD))]
    write("404.html", page(
        "ja", "/404.html", "404 | CONCRETE RESORT", "ページが見つかりません。",
        page_intro("404", "ページが見つかりません。")
        + '<div class="shell detail-body"><div><p>基本はエントランスフリー／ドネーション歓迎。回によって有料のときがあります</p>'
        '<a class="action" href="/">トップへ戻る</a></div></div>',
    ))
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
               'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n')
    for u, lastmod in urls:
        ja_url = u[3:] if u.startswith("/en/") else u
        en_url = u if u.startswith("/en/") else "/en" + u
        sitemap += (f"<url><loc>{BASE}{u}</loc>"
                    f"<lastmod>{lastmod}</lastmod>"
                    f'<xhtml:link rel="alternate" hreflang="ja" href="{BASE}{ja_url}"/>'
                    f'<xhtml:link rel="alternate" hreflang="en" href="{BASE}{en_url}"/>'
                    f'<xhtml:link rel="alternate" hreflang="x-default" href="{BASE}{ja_url}"/>'
                    "</url>\n")
    sitemap += "</urlset>\n"
    write("sitemap.xml", sitemap)
    # Search / answer-engine crawlers and AI training crawlers are listed
    # separately. All are allowed: discoverability is the site's purpose.
    # (Google-Extended is a training-use opt-out token, not a crawler.)
    write("robots.txt", f"""# CONCRETE RESORT - all crawlers welcome.
# Search and answer-engine crawlers
User-agent: Googlebot
Allow: /

User-agent: Bingbot
Allow: /

User-agent: Applebot
Allow: /

User-agent: DuckDuckBot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: Claude-User
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Perplexity-User
Allow: /

# AI training crawlers (allowed; block here if that policy ever changes)
User-agent: GPTBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Google-Extended
Allow: /

User-agent: *
Allow: /

Sitemap: {BASE}/sitemap.xml
""")
    lines = ["# CONCRETE RESORT", "",
             "> CONCRETE RESORT（コンクリートリゾート、愛称コンクリ）は、静岡県三島市のSHAKE&BAKE 3階で月1回やっているDJイベントです。日曜の昼下がりに、ソファに座ってゆっくり音楽とお酒を楽しむ時間です。かかる曲はその日のセレクター次第で、和モノ、シティ・ポップ、ソウル、ディスコ、レゲエ、ラヴァーズ・ロック、バレアリックなど、ジャンルは絞っていません。",
             "", "## 音楽性・スタイル", "",
             "- スタイル: " + "、".join(BRAND["style_keywords_ja"]) + "（" + ", ".join(BRAND["style_keywords"]) + "）",
             "- 代表的な音楽性: " + "、".join(BRAND["music_keywords_ja"]) + "（" + ", ".join(BRAND["music_keywords"]) + "）",
             "- 毎回全部かかるわけではありません。その日のセレクター次第です。各回の出演者・内容は開催アーカイブを参照してください。",
             "", "## 基本情報", "",
             "- 開催: 原則毎月第3日曜日 15:00–21:00（特別回・変更はInstagramで告知）",
             "- 会場: SHAKE&BAKE（シェイクアンドベイク）、グリッドビルの3階、〒411-0855 静岡県三島市本町6-6 グリッドビル 3階。お店は同じ建物の4階で、イベント会場は3階です",
             "- アクセス: 伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分",
             "- 料金: 基本はエントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）。回によって有料のときがあり、その場合はフライヤー・Instagramで告知。キャッシュオン",
             "- 予約: 不要", "- ホスト: Nakkason、Noby", "- 開始: 2024年11月",
             f"- Instagram: {IG}", f"- 会場Instagram: {VENUE_IG}",
             f"- Home: {BASE}/", f"- 開催アーカイブ: {BASE}/events/",
             f"- CONCRETE RESORTとは: {BASE}/about/", f"- FAQ: {BASE}/#faq",
             f"- English: {BASE}/en/",
             "", "## 次回", ""]
    upcoming = next((e for e in reversed(events) if e["date"] >= TODAY.isoformat()), None)
    lines.append((f"- 次回の確定告知: {upcoming['date']} ({BASE}/events/{upcoming['date']}/)" if upcoming
                  else f"- 次回予定（未確定・通常は毎月第3日曜日）: {next_regular_date(TODAY).isoformat()}。正式な告知: {IG}"))
    lines += ["", "## 開催履歴", ""]
    for e in (e for e in events if e["date"] < TODAY.isoformat()):
        admission = f" 入場料¥{e['price']:,}" if e.get("price") else ""
        lines.append(f"- {e['date']} {disp_time(e)} {e.get('title','CONCRETE RESORT')} — {guests_text(e,'ja')}{admission} ({BASE}/events/{e['date']}/)")
    lines += ["", "## English", "",
              "CONCRETE RESORT is a monthly DJ event in Mishima, Shizuoka, Japan, on the third floor of SHAKE&BAKE (Grid Building, 6-6 Honcho, Mishima). The restaurant is on the fourth floor of the same building; the event space is on the third floor. Usually the third Sunday of the month, 15:00–21:00. Sunday afternoon, music and drinks on the sofa. No reservation needed; entry is usually free with donations welcome, though some editions are paid (announced on the flyer/Instagram). Pay-as-you-go drinks. Hosted by Nakkason and Noby since November 2024.",
              "Style: " + ", ".join(BRAND["style_keywords"]) + ". Representative sounds: " + ", ".join(BRAND["music_keywords"]) + ". These describe the brand overall — not every genre plays at every edition; it depends on who's selecting that day.",
              f"Archive: {BASE}/en/events/", ""]
    write("llms.txt", "\n".join(lines))
    if INDEXNOW_KEY:
        # IndexNow ownership verification file: body must be exactly the key.
        write(f"{INDEXNOW_KEY}.txt", INDEXNOW_KEY)
    # Security headers (Cloudflare Pages _headers). CSP allows only what the
    # site actually uses: same-origin CSS/fonts/images (flyer SVGs embed
    # data: URIs), the Google Maps iframe, and Cloudflare Web Analytics
    # (script from static.cloudflareinsights.com, beacon to
    # cloudflareinsights.com). Inline <style> exists on map pages, hence
    # style-src 'unsafe-inline'; there is no inline executable script
    # (JSON-LD data blocks only).
    write("_headers", """/*
  Strict-Transport-Security: max-age=31536000; includeSubDomains
  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://cloudflareinsights.com; frame-src https://www.google.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'; upgrade-insecure-requests
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
  Cross-Origin-Opener-Policy: same-origin
""")
    write(".nojekyll", "")
    print(f"generated {len(urls)} urls, {len(events)} events -> {OUT}")

if __name__ == "__main__":
    main()
