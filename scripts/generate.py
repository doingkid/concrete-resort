#!/usr/bin/env python3
"""CONCRETE RESORT static site generator. Python stdlib only, no dependencies.
Reads data/events.json + site.config.json, writes docs/ (GitHub Pages source)."""
import html
import json
import shutil
from urllib.parse import urlencode, urlparse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"
cfg = json.loads((ROOT / "site.config.json").read_text())
BASE = cfg["base_url"].rstrip("/")
PREFIX = urlparse(BASE).path.rstrip("/")  # subpath hosting (GitHub Pages project site)
data = json.loads((ROOT / "data/events.json").read_text())
events = sorted(data["events"], key=lambda e: e["date"], reverse=True)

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
        parts.append("Open Decks（飛び込み歓迎）" if lang == "ja" else "Open Decks")
    return " / ".join(parts)

def event_jsonld(e, lang):
    d = date.fromisoformat(e["date"])
    title = e.get("title", "CONCRETE RESORT")
    desc_ja = (f"三島・SHAKE&BAKE 3FのDJイベント「{title}」{e['date']} {disp_time(e)}開催。"
               "ソファでのんびりお酒を飲むイベント。予約不要、エントランスフリー、ドネーション歓迎、キャッシュオン。")
    desc_en = (f"{title}: a relaxed DJ event at SHAKE&BAKE 3F, Mishima, on {e['date']} {disp_time(e)}. "
               "No reservation needed, free entrance, donations welcome, pay-as-you-go drinks.")
    performers = [{"@type": "Person", "name": g} for g in e.get("guests", [])]
    flyer = flyer_for(e)
    return {
        "@context": "https://schema.org", "@type": "MusicEvent",
        "name": title, "startDate": iso(d, e["start"]), "endDate": iso(d, e["end"]),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "description": desc_ja if lang == "ja" else desc_en,
        "url": f"{BASE}{'/en' if lang=='en' else ''}/events/{e['date']}/",
        **({"image": BASE + flyer} if flyer else {}),
        "location": {"@type": "Place", "name": VENUE["name"],
                     "address": {"@type": "PostalAddress", "postalCode": "411-0855",
                                 "addressRegion": "静岡県", "addressLocality": "三島市",
                                 "streetAddress": "本町6-6 グリッドビル 3階", "addressCountry": "JP"}},
        "organizer": {"@type": "Organization", "name": "CONCRETE RESORT", "url": BASE + "/", "sameAs": [IG]},
        "performer": performers,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "JPY",
                   "availability": "https://schema.org/InStock", "url": f"{BASE}/events/{e['date']}/"},
        "isAccessibleForFree": True,
    }

# Flyer artwork is optional per edition: events.json carries the flyer path
# (assets/flyers/YYYY-MM-DD.svg, taken from that edition's Instagram post).
# Images are base64-embedded SVG text files because the GitHub connector's
# snapshot-push only accepts UTF-8 text, not binary WebP.
# Editions without a flyer field simply render without artwork.
TODAY = datetime.now(timezone(timedelta(hours=9))).date()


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
        ("/events/", "Archive"),
        ("/about/", "About"),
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


def page(lang, path, title, desc, body, jsonld=None):
    alt = path[3:] if lang == "en" else "/en" + path
    lang_switch = localized("en" if lang == "ja" else "ja", "/") if path == "/404.html" else alt
    body = nav(lang, path, lang_switch) + f'<main id="main">{body}</main>' + footer(lang)
    if PREFIX:
        body = body.replace('href="/', f'href="{PREFIX}/').replace('src="/', f'src="{PREFIX}/')
    ld = ""
    if jsonld:
        payload = json.dumps(jsonld, ensure_ascii=False).replace("<", r"\u003c")
        ld = f'<script type="application/ld+json">{payload}</script>'
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{BASE}{path}">
<link rel="alternate" hreflang="ja" href="{BASE}{path if lang == 'ja' else alt}">
<link rel="alternate" hreflang="en" href="{BASE}{path if lang == 'en' else alt}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{BASE}{path}">
<meta property="og:locale" content="{'ja_JP' if lang == 'ja' else 'en_US'}">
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
        date_display = translated(lang, "日程は未発表", "Date to be announced")
        description = translated(lang, "通常は第3日曜 15:00–21:00", "Usually on the third Sunday, 15:00–21:00")
        call = action(IG, "Instagram")
    return f"""<section class="next-slot" aria-labelledby="next-heading">
<h2 id="next-heading" class="label">{label}</h2>
<p class="next-title">{date_display}</p>
<p class="next-time">{description}</p>
{call}
</section>"""


def poster(e, lang):
    title = translated(lang, "フライヤーを見る", "View this edition")
    return f"""<figure class="poster">
<a class="poster-art" href="{issue_path(e, lang)}">{flyer_image(e, lang)}</a>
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
    day = date.fromisoformat(post["posted_on"])
    label = translated(lang, "Instagramの最新投稿", "Latest Instagram post")
    alt = esc(translated(lang, "CONCRETE RESORTのInstagram投稿画像", "CONCRETE RESORT Instagram post image"))
    link = translated(lang, "投稿を見る", "View post")
    return f"""<figure class="poster hero-poster" aria-label="{label}">
<a class="poster-art" href="{url}"><img src="/{esc(image)}" alt="{alt}"
 width="{post['width']}" height="{post['height']}" fetchpriority="high" decoding="async"></a>
<figcaption><span>Instagram · <time datetime="{day}">{day:%Y.%m.%d}</time></span>
<a href="{url}">{link} {direction()}</a></figcaption>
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
    price = translated(
        lang,
        "エントランスフリー／ドネーション歓迎<br>飲食はキャッシュオン（その都度払い）",
        "Entrance Free / Donation Welcome<br>Pay-as-you-go drinks (cash-on)",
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
    caption = translated(lang, "三島広小路駅から徒歩約4分。会場はグリッドビルの3階です。",
                         "About a four-minute walk from Mishima-Hirokoji Station. The event is on the third floor of the Grid Building.")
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
    note = translated(lang, "税込。ドリンクはキャッシュオン（その都度払い）。",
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
        "CONCRETE RESORT（コンクリートリゾート）は静岡県三島市のSHAKE&BAKE 3Fで原則毎月第3日曜日15:00–21:00に開催される、ソファでのんびりお酒を飲むDJイベント。予約不要、エントランスフリー、ドネーション歓迎、キャッシュオン。",
        "CONCRETE RESORT is a relaxed monthly DJ event at SHAKE&BAKE 3F in Mishima, Shizuoka, held in principle on the third Sunday monthly, 15:00-21:00. No reservation, free entrance, donations welcome, pay-as-you-go drinks.",
    )
    faq = home_faq(lang)
    organization = {
        "@type": "Organization", "name": "CONCRETE RESORT", "url": BASE + localized(lang, "/"),
        "sameAs": [IG], "foundingDate": "2024-11",
        "description": translated(
            lang,
            '静岡県三島市のSHAKE&BAKE 3Fで原則毎月第3日曜日15:00-21:00に開催される、ソファでのんびりお酒を飲むDJイベント。予約不要、エントランスフリー、ドネーション歓迎、キャッシュオン。',
            'A relaxed monthly DJ event at SHAKE&BAKE 3F in Mishima, Shizuoka, Japan, held in principle on the third Sunday of every month, 15:00-21:00. No reservation needed, free entrance, donations welcome, pay-as-you-go drinks.',
        ),
    }
    if ja:
        organization["alternateName"] = "コンクリートリゾート"
    jsonld = {"@context": "https://schema.org", "@graph": [
        organization,
        {"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}}
            for q, a in faq
        ]},
    ]}
    past = [e for e in events if e["date"] < TODAY.isoformat()]
    upcoming = next((e for e in reversed(events) if e["date"] >= TODAY.isoformat()), None)
    hero = instagram_hero(lang)
    archive_link = action(localized(lang, "/events/"), translated(lang, "開催一覧へ", "Full archive"))
    about_link = action(localized(lang, "/about/"), translated(lang, "CONCRETE RESORTについて", "About CONCRETE RESORT"))
    menu_link = action(localized(lang, "/about/#menu"), translated(lang, "ドリンクメニュー", "Drinks menu"))
    tagline = translated(lang, "ソファでのんびりお酒を飲むDJイベント",
                         "A monthly DJ event at SHAKE&amp;BAKE 3F.")
    intro = translated(
        lang,
        "静岡県三島市、SHAKE&amp;BAKEの3階で開く月1回のDJイベント。ふらっと一杯だけでも、ソファでゆっくり選曲を楽しんでも。ホストはNakkasonとNoby。ゲストDJやオープンデッキの回もあります。",
        "A monthly DJ gathering upstairs at SHAKE&amp;BAKE in Mishima, Shizuoka. Drop in for a drink or settle into a sofa and listen for a while. Hosted by Nakkason and Noby, with guest selectors and open decks on some dates.",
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
<p class="admission" lang="en">Entrance Free / Donation Welcome</p>
</div>
{next_section(lang, upcoming)}
{hero}
</div></section>
<section class="shell archive-section">
<div class="section-bar">{archive}{archive_link}</div>
{archive_rows(past[:5], lang)}
</section>
<section id="access" class="visit-section"><div class="shell visit-grid">
<div>{visit}<p class="intro">{intro}</p><div class="visit-links">{about_link}{menu_link}</div>{room_photo(lang)}</div>
<div>{venue_map(lang)}{table(visit_rows(lang))}</div>
</div></section>
<section class="shell faq-section">
{questions}<dl class="faq">{faq_html}</dl>
</section>"""
    return page(lang, localized(lang, "/"), title, desc, body, jsonld)


def page_intro(title, subtitle, label=""):
    return f"""<header class="page-intro"><div class="shell">
{f'<p class="label">{label}</p>' if label else ''}
<h1>{title}</h1><p class="intro-subtitle">{subtitle}</p>
</div></header>"""


def events_index(lang):
    title = translated(lang, "開催アーカイブ | CONCRETE RESORT", "Archive | CONCRETE RESORT")
    desc = translated(lang, "CONCRETE RESORT（三島・SHAKE&BAKE 3F）の過去の開催回一覧。原則毎月第3日曜15:00–21:00、エントランスフリー、ドネーション歓迎。",
                      "Archive of CONCRETE RESORT editions at SHAKE&BAKE 3F, Mishima. Third Sunday monthly, 15:00-21:00, free entrance, donations welcome.")
    past = [e for e in events if e["date"] < TODAY.isoformat()]
    upcoming = [e for e in events if e["date"] >= TODAY.isoformat()]
    illustrated = [e for e in past if flyer_for(e)]
    group = ""
    if upcoming:
        group = heading("Upcoming", translated(lang, "今後の開催", "Upcoming dates")) + archive_rows(upcoming, lang)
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
    regular = translated(lang, "エントランスフリー／ドネーション歓迎", "Entrance Free / Donation Welcome")
    archive_label = translated(lang, "これまでの記録", "Archive")
    body = page_intro(archive_label, subtitle)
    body += f'<div class="shell archive-index">{group}<p class="note">{regular}</p></div>{gallery}'
    return page(lang, localized(lang, "/events/"), title, desc, body)


def about_page(lang):
    title = translated(lang, "CONCRETE RESORTとは | 三島・SHAKE&BAKE 3FのDJイベント",
                       "About | CONCRETE RESORT, Mishima")
    desc = translated(
        lang,
        "CONCRETE RESORT（コンクリートリゾート）とは: 2024年11月開始、三島・SHAKE&BAKE 3Fで原則毎月第3日曜15:00–21:00開催の、ソファでのんびりお酒を飲むDJイベント。ホストNakkason/Noby、エントランスフリー、ドネーション歓迎。",
        "About CONCRETE RESORT: a relaxed monthly DJ event at SHAKE&BAKE 3F, Mishima, since November 2024. Third Sunday monthly 15:00-21:00, hosted by Nakkason and Noby, free entrance, donations welcome.",
    )
    lead = translated(lang, "選曲を聴きながら、お酒やコーヒーを。", "A place to sit, listen and have a drink.")
    intro = translated(
        lang,
        "CONCRETE RESORT（コンクリートリゾート）は、静岡県三島市のSHAKE&amp;BAKE 3Fで開かれる月1回のDJイベントです。踊っても、ソファに座ってゆったりした選曲をBGMにお酒やコーヒーを楽しんでも。日曜の昼下がりにふらっと一杯だけでも、友人と長居しても歓迎です。",
        "CONCRETE RESORT is a monthly DJ event upstairs at SHAKE&amp;BAKE in Mishima, Shizuoka. Dance if you like, or settle into the sofa for a drink or coffee and some laid-back selections. Drop in solo for one drink on a Sunday afternoon or stay all evening with friends.",
    )
    decks = translated(
        lang,
        "NakkasonとNobyがホストを務めます。回によってゲストDJ・セレクターを招いたり、オープンデッキを開いたりします。オープンデッキの回はレコードやPCを持ち込んで選曲できます。",
        "Nakkason and Noby host, with guest DJs and selectors on some dates. On open-decks editions, you can bring records or a laptop and play.",
    )
    history = [
        (translated(lang, "2024年11月", "Nov 2024"), translated(lang, "普段は開放されていないSHAKE&amp;BAKE 3階を知ってもらうため、深夜開催の定期営業イベントとして開始。", "Started as a late-night event to open up SHAKE&amp;BAKE’s usually closed third floor.")),
        (translated(lang, "2025年11月", "Nov 2025"), translated(lang, "お昼オープンの回を実施。", "First daytime edition.")),
        (translated(lang, "2026年1月", "Jan 2026"), translated(lang, "お昼開催（15:00–21:00）に移行。", "Moved to daytime hours (15:00–21:00).")),
        (translated(lang, "2026年3月", "Mar 2026"), translated(lang, "原則毎月第3日曜日の開催に。", "Settled on the third Sunday of every month, in principle.")),
    ]
    specials = translated(lang, "三嶋大祭りに合わせた夜開催や、他イベントとの合同開催もあります。", "Special editions include sessions during the Mishima Grand Festival and collaborations with other parties.")
    about_title = translated(lang, "三島、本町の3階", "Upstairs in Mishima")
    about = heading("About", translated(lang, "ソファと選曲", "The room and the music"))
    timeline = heading("History", translated(lang, "深夜から日曜の午後へ", "From late nights to Sundays"))
    visit = heading("Visit", translated(lang, "会場とアクセス", "Venue &amp; access"))
    archive_url = localized(lang, "/events/")
    archive_label = translated(lang, "開催アーカイブ", "Event archive")
    body = page_intro(about_title, lead, "Mishima, Shizuoka")
    body += f"""<div class="shell about-body">
<section class="about-concept"><div>{about}<p>{intro}</p><p>{decks}</p></div>{room_photo(lang)}</section>
<section class="split-section">{timeline}<div>{table(history)}<p>{specials}</p>{action(archive_url, archive_label)}</div></section>
<section id="access" class="split-section">{visit}<div>{venue_map(lang)}{table(visit_rows(lang))}</div></section>
{drinks_menu(lang)}
</div>"""
    return page(lang, localized(lang, "/about/"), title, desc, body)


def event_page(e, lang):
    day = e["date"]
    title = e.get("title", "CONCRETE RESORT")
    note = e.get(f"note_{lang}", "")
    names = guests_text(e, lang)
    subtitle = f'{date_label(e, lang)} · {disp_time(e)} · SHAKE&amp;BAKE 3F'
    desc = translated(
        lang,
        f"{title} {day} {disp_time(e)} 三島・SHAKE&BAKE 3F。エントランスフリー、ドネーション歓迎、予約不要。出演: {names}",
        f"{title} on {day} {disp_time(e)} at SHAKE&BAKE 3F, Mishima. Free entrance, donations welcome, no reservation. Lineup: {names}",
    )
    body = page_intro(esc(title), subtitle)
    archive_label = translated(lang, "開催アーカイブへ", "Back to archive")
    details = visit_rows(lang, e)
    if names:
        details.insert(-1, (translated(lang, "出演", "Lineup"), esc(names)))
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
{action(localized(lang, "/events/"), archive_label)}
</div>"""
    body += f'<div class="shell detail-body{" has-art" if art else ""}">{content}{art}</div>'
    return page(lang, issue_path(e, lang), f"{title} {day} | CONCRETE RESORT", desc, body, event_jsonld(e, lang))


def home_faq(lang):
    if lang == "ja":
        return [
            ("CONCRETE RESORTはいつ開催されますか？", "原則毎月第3日曜日の15:00から21:00です。特別回や変更がある場合はInstagram（@concrete_resort）で告知します。"),
            ("予約は必要ですか？料金はいくらですか？", "予約は不要です。エントランスフリー（ドネーション歓迎）で、飲食はキャッシュオン（その都度払い）です。"),
            ("会場はどこですか？", "SHAKE&BAKE（シェイクアンドベイク）、静岡県三島市本町6-6 グリッドビルの3階です。伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分です。"),
            ("一人でも行けますか？", "はい。ソファでくつろぐスタイルなので、一人でふらっと寄るのに向いています。"),
        ]
    return [
        ("When is CONCRETE RESORT held?", "In principle on the third Sunday of every month, 15:00–21:00. Special editions and schedule changes are announced on Instagram (@concrete_resort)."),
        ("Do I need a reservation? How much does it cost?", "No reservation needed. Entrance is free (donations welcome) and drinks are pay-as-you-go."),
        ("Where is the venue?", "SHAKE&BAKE 3F, 3rd floor, Grid Building, 6-6 Honcho, Mishima, Shizuoka. About a 4-minute walk from Mishima-Hirokoji Station on the Izuhakone Railway Sunzu Line."),
        ("Can I come alone?", "Yes. It is a sofa-lounging style event, perfect for dropping in solo for one drink."),
    ]


def write(path, content):
    p = OUT / path.lstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    urls = ["/", "/en/", "/about/", "/en/about/", "/events/", "/en/events/"]
    write("index.html", home_page("ja"))
    write("en/index.html", home_page("en"))
    write("about/index.html", about_page("ja"))
    write("en/about/index.html", about_page("en"))
    write("events/index.html", events_index("ja"))
    write("en/events/index.html", events_index("en"))
    for e in events:
        write(f"events/{e['date']}/index.html", event_page(e, "ja"))
        write(f"en/events/{e['date']}/index.html", event_page(e, "en"))
        urls += [f"/events/{e['date']}/", f"/en/events/{e['date']}/"]
    write("404.html", page(
        "ja", "/404.html", "404 | CONCRETE RESORT", "ページが見つかりません。",
        page_intro("404", "ページが見つかりません。")
        + '<div class="shell detail-body"><div><p>エントランスフリー／ドネーション歓迎</p>'
        '<a class="action" href="/">トップへ戻る</a></div></div>',
    ))
    sitemap = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for u in urls:
        sitemap += f"<url><loc>{BASE}{u}</loc></url>\n"
    sitemap += "</urlset>\n"
    write("sitemap.xml", sitemap)
    write("robots.txt", f"""User-agent: *
Allow: /

User-agent: GPTBot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Google-Extended
Allow: /

Sitemap: {BASE}/sitemap.xml
""")
    lines = ["# CONCRETE RESORT", "",
             "> CONCRETE RESORT（コンクリートリゾート）は、静岡県三島市のSHAKE&BAKE 3Fで開催される、ソファでのんびりお酒を飲む月1回のDJイベントです。",
             "", "## 基本情報", "",
             "- 開催: 原則毎月第3日曜日 15:00–21:00（特別回・変更はInstagramで告知）",
             "- 会場: SHAKE&BAKE（シェイクアンドベイク）、グリッドビルの3階、〒411-0855 静岡県三島市本町6-6 グリッドビル 3階",
             "- アクセス: 伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分",
             "- 料金: エントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）、キャッシュオン",
             "- 予約: 不要", "- ホスト: Nakkason、Noby", "- 開始: 2024年11月",
             f"- Instagram: {IG}", f"- Home: {BASE}/", f"- 開催アーカイブ: {BASE}/events/",
             "", "## 開催履歴", ""]
    for e in events:
        lines.append(f"- {e['date']} {disp_time(e)} {e.get('title','CONCRETE RESORT')} — {guests_text(e,'ja')} ({BASE}/events/{e['date']}/)")
    lines += ["", "## English", "",
              "CONCRETE RESORT is a relaxed monthly DJ event in Mishima, Shizuoka, Japan, held in principle on the third Sunday of every month, 15:00–21:00, at SHAKE&BAKE, on the 3rd floor of the Grid Building (6-6 Honcho, Mishima). No reservation needed, free entrance, donations welcome, pay-as-you-go drinks. Hosted by Nakkason and Noby since November 2024.",
              f"Archive: {BASE}/en/events/", ""]
    write("llms.txt", "\n".join(lines))
    write(".nojekyll", "")
    print(f"generated {len(urls)} urls, {len(events)} events -> {OUT}")

if __name__ == "__main__":
    main()
