#!/usr/bin/env python3
"""CONCRETE RESORT static site generator. Python stdlib only, no dependencies.
Reads data/events.json + site.config.json, writes docs/ (GitHub Pages source)."""
import json, html, os, shutil
from urllib.parse import urlparse
from datetime import date, timedelta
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

CSS = """
:root{--green:#173f2c;--cream:#f4ecd9;--orange:#e07b2a;--ink:#22201b;--muted:#6b6353;--line:#ddd0b4}
*{box-sizing:border-box}body{margin:0;background:var(--cream);color:var(--ink);
font-family:"Hiragino Kaku Gothic ProN","Hiragino Sans","Noto Sans JP",sans-serif;line-height:1.9}
header{background:var(--green);color:var(--cream);padding:56px 24px 48px;position:relative;overflow:hidden}
header .sun{position:absolute;right:-70px;top:-70px;width:280px;height:280px;border-radius:50%;
background:radial-gradient(circle at 40% 40%,#f2b04e,#e07b2a 60%,#c95a3a)}
.wrap{max-width:780px;margin:0 auto;padding:0 24px;position:relative}
.kicker{letter-spacing:.35em;font-size:12px;color:var(--orange);font-weight:700;margin:0}
h1{font-size:clamp(38px,8.5vw,68px);line-height:1.05;margin:10px 0;letter-spacing:.01em}
.lead{font-size:18px;margin:0}
.badge{display:inline-block;border:2px solid var(--cream);border-radius:999px;padding:2px 14px;font-size:13px;margin-top:18px}
main{padding:40px 0 72px}
h2{font-size:15px;letter-spacing:.25em;color:var(--orange);margin:52px 0 14px}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:11px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{width:32%;color:var(--muted);font-weight:600;white-space:nowrap}
a{color:inherit;text-underline-offset:3px}
.event-list{list-style:none;margin:0;padding:0}
.event-list li{border-bottom:1px solid var(--line);padding:14px 4px}
.event-list .d{font-weight:700;font-size:17px}
.event-list .g{color:var(--muted);font-size:14px}
.note{color:var(--muted);font-size:14px}
nav.lang{font-size:13px;margin-bottom:8px}
nav.lang a{color:var(--cream)}
footer{border-top:1px solid var(--line);padding:24px 0 48px;color:var(--muted);font-size:14px}
.circle{width:150px;height:150px;border-radius:50%;margin:8px 0 4px;
background:linear-gradient(180deg,#f6c453 0%,#e07b2a 45%,#b84a5e 75%,#173f2c 100%)}
"""

def esc(s): return html.escape(str(s), quote=True)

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
    return {
        "@context": "https://schema.org", "@type": "MusicEvent",
        "name": title, "startDate": iso(d, e["start"]), "endDate": iso(d, e["end"]),
        "eventStatus": "https://schema.org/EventScheduled",
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "description": desc_ja if lang == "ja" else desc_en,
        "url": f"{BASE}{'/en' if lang=='en' else ''}/events/{e['date']}/",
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

def page(lang, path, title, desc, body, jsonld=None):
    alt = path.replace("/en/", "/", 1) if lang == "en" else ("/en" + path if path != "/" else "/en/")
    ld = ""
    if jsonld:
        ld = '<script type="application/ld+json">' + json.dumps(jsonld, ensure_ascii=False) + "</script>"
    if PREFIX:
        body = body.replace('href="/', f'href="{PREFIX}/')
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{BASE}{path}">
<link rel="alternate" hreflang="ja" href="{BASE}{path if lang=='ja' else alt}">
<link rel="alternate" hreflang="en" href="{BASE}{path if lang=='en' else alt}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{BASE}{path}">
<meta property="og:locale" content="{'ja_JP' if lang=='ja' else 'en_US'}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Crect width='100' height='100' fill='%23173f2c'/%3E%3Ccircle cx='50' cy='50' r='30' fill='%23e07b2a'/%3E%3C/svg%3E">
<style>{CSS}</style>
{ld}
</head>
<body>
{body}
</body>
</html>
"""

def header(lang, h1, lead, badge):
    alt_label, alt_href = ("English", "/en/") if lang == "ja" else ("日本語", "/")
    return f"""<header><div class="sun"></div><div class="wrap">
<nav class="lang"><a href="{alt_href}">{alt_label}</a></nav>
<p class="kicker">MISHIMA, SHIZUOKA — DJ EVENT</p>
<h1>{h1}</h1><p class="lead">{lead}</p>
<span class="badge">{badge}</span>
</div></header>"""

def footer(lang):
    if lang == "ja":
        return f"""<footer><div class="wrap">CONCRETE RESORT — 三島・SHAKE&amp;BAKE 3F<br>
Instagram: <a href="{IG}">@concrete_resort</a> ／ 会場: <a href="{VENUE_IG}">@shake_and_bake.open_air</a><br>
<span class="note">With love and respect to the source - bridge</span></div></footer>"""
    return f"""<footer><div class="wrap">CONCRETE RESORT — SHAKE&amp;BAKE 3F, Mishima<br>
Instagram: <a href="{IG}">@concrete_resort</a> / Venue: <a href="{VENUE_IG}">@shake_and_bake.open_air</a><br>
<span class="note">With love and respect to the source - bridge</span></div></footer>"""

def event_rows(lang, limit=None):
    rows = []
    for e in events[:limit]:
        d = date.fromisoformat(e["date"])
        wk = WEEK_JA[d.weekday()] if lang == "ja" else WEEK_EN[d.weekday()]
        prefix = "/en" if lang == "en" else ""
        title = e.get("title", "")
        rows.append(f'<li><a class="d" href="{prefix}/events/{e["date"]}/">{e["date"]} ({wk}) {disp_time(e)}</a>'
                    + (f' <span>{esc(title)}</span>' if title else "")
                    + f'<br><span class="g">{esc(guests_text(e, lang))}</span></li>')
    return '<ul class="event-list">' + "\n".join(rows) + "</ul>"


def next_event():
    today = date.today()
    future = [e for e in events if date.fromisoformat(e["date"]) >= today]
    return min(future, key=lambda e: e["date"]) if future else None

def next_section(lang):
    e = next_event()
    if lang == "ja":
        if e:
            d = date.fromisoformat(e["date"]); wk = WEEK_JA[d.weekday()]
            return (f'<h2>次回開催</h2><p><a class="d" href="/events/{e["date"]}/">'
                    f'{e["date"]}（{wk}）{disp_time(e)}</a> SHAKE&amp;BAKE 3F<br>'
                    f'<span class="g">{esc(guests_text(e,"ja"))}</span><br>'
                    'エントランスフリー／ドネーション歓迎、予約不要、キャッシュオン。</p>')
        return ('<h2>次回開催</h2><p>原則 <strong>毎月第3日曜日 15:00–21:00</strong>、SHAKE&amp;BAKE 3Fで開催します。'
                'エントランスフリー／ドネーション歓迎、予約不要、キャッシュオン。'
                f'特別回や変更はInstagram <a href="{IG}">@concrete_resort</a> で告知します。</p>')
    if e:
        d = date.fromisoformat(e["date"]); wk = WEEK_EN[d.weekday()]
        return (f'<h2>NEXT EVENT</h2><p><a class="d" href="/en/events/{e["date"]}/">'
                f'{e["date"]} ({wk}) {disp_time(e)}</a> at SHAKE&amp;BAKE 3F<br>'
                f'<span class="g">{esc(guests_text(e,"en"))}</span><br>'
                'Entrance Free / Donation Welcome, no reservation, pay-as-you-go drinks.</p>')
    return ('<h2>NEXT EVENT</h2><p>Held in principle on the <strong>third Sunday of every month, 15:00–21:00</strong> '
            'at SHAKE&amp;BAKE 3F. Entrance Free / Donation Welcome, no reservation, pay-as-you-go drinks. '
            f'Special editions are announced on Instagram <a href="{IG}">@concrete_resort</a>.</p>')

def top_ja():
    faq = [
        ("CONCRETE RESORTはいつ開催されますか？", "原則毎月第3日曜日の15:00から21:00です。特別回や変更がある場合はInstagram（@concrete_resort）で告知します。"),
        ("予約は必要ですか？料金はいくらですか？", "予約は不要です。エントランスフリー（ドネーション歓迎）で、飲食はキャッシュオン（その都度払い）です。"),
        ("会場はどこですか？", "SHAKE&BAKE（シェイクアンドベイク）、静岡県三島市本町6-6 グリッドビルの3階です。伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分です。"),
        ("一人でも行けますか？", "はい。ソファでくつろぐスタイルなので、一人でふらっと寄るのに向いています。"),
    ]
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "name": "CONCRETE RESORT", "alternateName": "コンクリートリゾート",
         "url": BASE + "/", "sameAs": [IG], "foundingDate": "2024-11",
         "description": "静岡県三島市のSHAKE&BAKE 3Fで原則毎月第3日曜日15:00-21:00に開催される、ソファでのんびりお酒を飲むDJイベント。予約不要、エントランスフリー、ドネーション歓迎、キャッシュオン。"},
        {"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}]}
    body = header("ja", "CONCRETE<br>RESORT", "ソファでのんびりお酒を飲むDJイベント。",
                  "原則 毎月第3日曜 15:00–21:00 ／ ENTRANCE FREE")
    body += f"""<main><div class="wrap">
<div class="circle" aria-hidden="true"></div>
{next_section('ja')}
<p>CONCRETE RESORT（コンクリートリゾート）は、静岡県三島市のSHAKE&amp;BAKE 3Fで開かれる月1回のDJイベントです。2024年11月に、普段は開放されていない3階を知ってもらうための定期営業イベントとして始まりました。</p>
<p>クラブのように踊る場所ではなく、ソファに座ってゆったりした選曲をBGMに、お酒やコーヒーを楽しむ場所です。日曜の昼下がりにふらっと一杯、散歩の途中や夕飯前の寄り道にも。少しだけ寄るのも、長居するのも歓迎です。回によってゲストDJ・セレクターを招いたり、オープンデッキで飛び込み参加を受け付けたりします。</p>
<h2>基本情報</h2>
<table>
<tr><th>開催</th><td>原則 毎月第3日曜日 15:00–21:00</td></tr>
<tr><th>会場</th><td>SHAKE&amp;BAKE（シェイクアンドベイク）— グリッドビルの3階<br>{VENUE['address']}</td></tr>
<tr><th>アクセス</th><td>伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分</td></tr>
<tr><th>料金</th><td>エントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）<br>飲食はキャッシュオン（その都度払い）</td></tr>
<tr><th>予約</th><td>不要</td></tr>
<tr><th>ホスト</th><td>Nakkason、Noby</td></tr>
</table>
<p class="note">特別回や開催日時の変更がある場合はInstagramで告知します。最新情報は <a href="{IG}">@concrete_resort</a> をご確認ください。</p>
<h2>開催アーカイブ</h2>
{event_rows('ja', 8)}
<p><a href="/events/">すべての開催回を見る</a> ／ <a href="/about/">CONCRETE RESORTとは</a></p>
<h2>よくある質問</h2>
{''.join(f'<p><strong>{esc(q)}</strong><br>{esc(a)}</p>' for q, a in faq)}
<h2>リンク</h2>
<p>Instagram（最新情報）: <a href="{IG}">@concrete_resort</a><br>
会場 SHAKE&amp;BAKE: <a href="{VENUE_IG}">@shake_and_bake.open_air</a></p>
</div></main>""" + footer("ja")
    return page("ja", "/", "CONCRETE RESORT | 三島・SHAKE&BAKE 3FのDJイベント",
                "CONCRETE RESORT（コンクリートリゾート）は静岡県三島市のSHAKE&BAKE 3Fで原則毎月第3日曜日15:00–21:00に開催される、ソファでのんびりお酒を飲むDJイベント。予約不要、エントランスフリー、ドネーション歓迎、キャッシュオン。",
                body, ld)

def top_en():
    faq = [
        ("When is CONCRETE RESORT held?", "In principle on the third Sunday of every month, 15:00–21:00. Special editions and schedule changes are announced on Instagram (@concrete_resort)."),
        ("Do I need a reservation? How much does it cost?", "No reservation needed. Entrance is free (donations welcome) and drinks are pay-as-you-go."),
        ("Where is the venue?", "SHAKE&BAKE 3F, 3rd floor, Grid Building, 6-6 Honcho, Mishima, Shizuoka. About a 4-minute walk from Mishima-Hirokoji Station on the Izuhakone Railway Sunzu Line."),
        ("Can I come alone?", "Yes. It is a sofa-lounging style event, perfect for dropping in solo for one drink."),
    ]
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Organization", "name": "CONCRETE RESORT", "url": BASE + "/en/", "sameAs": [IG],
         "foundingDate": "2024-11",
         "description": "A relaxed monthly DJ event at SHAKE&BAKE 3F in Mishima, Shizuoka, Japan, held in principle on the third Sunday of every month, 15:00-21:00. No reservation needed, free entrance, donations welcome, pay-as-you-go drinks."},
        {"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}]}
    body = header("en", "CONCRETE<br>RESORT", "A relaxed hangout on the sofa, with drinks and BGM.",
                  "3RD SUNDAY MONTHLY 15:00–21:00 / ENTRANCE FREE")
    body += f"""<main><div class="wrap">
<div class="circle" aria-hidden="true"></div>
{next_section('en')}
<p>CONCRETE RESORT is a monthly DJ event on the 3rd floor of SHAKE&amp;BAKE in Mishima, Shizuoka, Japan. It started in November 2024 as a regular event to open up the venue's usually-closed third floor.</p>
<p>It is not a dance club: lounge on the sofa, enjoy relaxed selections as BGM, and have a drink or coffee. Drop in for one drink on a Sunday afternoon, or stay all evening. Some editions feature guest DJs/selectors, others are open decks.</p>
<h2>DETAILS</h2>
<table>
<tr><th>When</th><td>In principle, the third Sunday of every month, 15:00–21:00</td></tr>
<tr><th>Venue</th><td>SHAKE&amp;BAKE — 3rd floor of the Grid Building<br>{VENUE['address_en']}</td></tr>
<tr><th>Access</th><td>About a 4-minute walk from Mishima-Hirokoji Station (Izuhakone Railway Sunzu Line)</td></tr>
<tr><th>Price</th><td>Entrance Free / Donation Welcome<br>Drinks are pay-as-you-go (cash-on)</td></tr>
<tr><th>Reservation</th><td>Not required</td></tr>
<tr><th>Hosts</th><td>Nakkason and Noby</td></tr>
</table>
<p class="note">Special editions and schedule changes are announced on Instagram. See <a href="{IG}">@concrete_resort</a> for the latest.</p>
<h2>ARCHIVE</h2>
{event_rows('en', 8)}
<p><a href="/en/events/">See all editions</a> / <a href="/en/about/">About CONCRETE RESORT</a></p>
<h2>FAQ</h2>
{''.join(f'<p><strong>{esc(q)}</strong><br>{esc(a)}</p>' for q, a in faq)}
<h2>LINKS</h2>
<p>Instagram (latest info): <a href="{IG}">@concrete_resort</a><br>
Venue SHAKE&amp;BAKE: <a href="{VENUE_IG}">@shake_and_bake.open_air</a></p>
</div></main>""" + footer("en")
    return page("en", "/en/", "CONCRETE RESORT | DJ event at SHAKE&BAKE 3F, Mishima",
                "CONCRETE RESORT is a relaxed monthly DJ event at SHAKE&BAKE 3F in Mishima, Shizuoka, held in principle on the third Sunday monthly, 15:00-21:00. No reservation, free entrance, donations welcome, pay-as-you-go drinks.",
                body, ld)


def about_page(lang):
    if lang == "ja":
        body = header("ja", "CONCRETE RESORTとは", "ソファでのんびりお酒を飲むDJイベント。", "ENTRANCE FREE / DONATION WELCOME")
        body += f"""<main><div class="wrap">
<h2>コンセプト</h2>
<p>CONCRETE RESORT（コンクリートリゾート）は、静岡県三島市のSHAKE&amp;BAKE 3Fで開かれる月1回のDJイベントです。クラブのように踊る場所ではなく、ソファに座ってゆったりした選曲をBGMに、お酒やコーヒーを楽しむ場所。「踊ってもいいし、ソファでリラックスして過ごしてもいい」ラウンジ的な空間づくりを大切にしています。</p>
<h2>沿革</h2>
<table>
<tr><th>2024年11月</th><td>普段は開放されていないSHAKE&amp;BAKE 3階を知ってもらうための定期営業イベントとして開始。当初は深夜開催でした。</td></tr>
<tr><th>2025年11月</th><td>お昼オープンの回を実施。</td></tr>
<tr><th>2026年1月</th><td>お昼開催（15:00–21:00）に移行。</td></tr>
<tr><th>2026年3月</th><td>原則毎月第3日曜日の開催に。</td></tr>
</table>
<p class="note">三嶋大祭りに合わせた夜開催や、他イベントとの合同開催などの特別回もあります。開催履歴は<a href="/events/">アーカイブ</a>をご覧ください。</p>
<h2>ホスト</h2>
<p>Nakkason と Noby の2人がホストを務めます。回によってゲストDJ・セレクターを招いたり、オープンデッキで飛び込み参加を受け付けたりします。</p>
<h2>会場アクセス</h2>
<table>
<tr><th>会場</th><td>SHAKE&amp;BAKE（シェイクアンドベイク）— グリッドビルの3階<br>{VENUE['address']}</td></tr>
<tr><th>アクセス</th><td>伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分</td></tr>
<tr><th>開催</th><td>原則 毎月第3日曜日 15:00–21:00</td></tr>
<tr><th>料金</th><td>エントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）、キャッシュオン、予約不要</td></tr>
</table>
<h2>楽しみ方</h2>
<p>日曜の昼下がりにふらっと一杯、散歩の途中や夕飯前の寄り道にも。一人で来てソファでぼーっとするのも、友人と長居するのも歓迎です。オープンデッキの回はレコードやPCを持ち込んでかけることもできます（はげしすぎない曲が合います）。</p>
<p>最新情報はInstagram <a href="{IG}">@concrete_resort</a>、会場は <a href="{VENUE_IG}">@shake_and_bake.open_air</a> をご確認ください。</p>
</div></main>""" + footer("ja")
        return page("ja", "/about/", "CONCRETE RESORTとは | 三島・SHAKE&BAKE 3FのDJイベント",
                    "CONCRETE RESORT（コンクリートリゾート）とは: 2024年11月開始、三島・SHAKE&BAKE 3Fで原則毎月第3日曜15:00–21:00開催の、ソファでのんびりお酒を飲むDJイベント。ホストNakkason/Noby、エントランスフリー、ドネーション歓迎。",
                    body)
    body = header("en", "ABOUT", "A relaxed hangout on the sofa, with drinks and BGM.", "ENTRANCE FREE / DONATION WELCOME")
    body += f"""<main><div class="wrap">
<h2>CONCEPT</h2>
<p>CONCRETE RESORT is a monthly DJ event on the 3rd floor of SHAKE&amp;BAKE in Mishima, Shizuoka, Japan. It is not a dance club: lounge on the sofa, enjoy relaxed selections as BGM, and have a drink or coffee. Dance if you like, or just relax — a lounge-style space that fits into everyday life.</p>
<h2>HISTORY</h2>
<table>
<tr><th>Nov 2024</th><td>Started as a regular event to open up SHAKE&amp;BAKE's usually-closed third floor. Originally a late-night event.</td></tr>
<tr><th>Nov 2025</th><td>First daytime edition.</td></tr>
<tr><th>Jan 2026</th><td>Moved to daytime hours (15:00–21:00).</td></tr>
<tr><th>Mar 2026</th><td>Settled on the third Sunday of every month, in principle.</td></tr>
</table>
<p class="note">Special editions include festival-night sessions for the Mishima Grand Festival and joint events with other parties. See the <a href="/en/events/">archive</a> for past editions.</p>
<h2>HOSTS</h2>
<p>Hosted by Nakkason and Noby. Some editions feature guest DJs/selectors, others are open decks.</p>
<h2>VENUE &amp; ACCESS</h2>
<table>
<tr><th>Venue</th><td>SHAKE&amp;BAKE — 3rd floor of the Grid Building<br>{VENUE['address_en']}</td></tr>
<tr><th>Access</th><td>About a 4-minute walk from Mishima-Hirokoji Station (Izuhakone Railway Sunzu Line)</td></tr>
<tr><th>When</th><td>In principle, the third Sunday of every month, 15:00–21:00</td></tr>
<tr><th>Price</th><td>Entrance Free / Donation Welcome, pay-as-you-go drinks, no reservation</td></tr>
</table>
<h2>HOW TO ENJOY</h2>
<p>Drop in for one drink on a Sunday afternoon, on a walk or before dinner. Come solo and zone out on the sofa, or stay all evening with friends. On open-decks editions you can bring records or a laptop and play (nothing too intense fits best).</p>
<p>Latest info: Instagram <a href="{IG}">@concrete_resort</a> / Venue: <a href="{VENUE_IG}">@shake_and_bake.open_air</a></p>
</div></main>""" + footer("en")
    return page("en", "/en/about/", "About | CONCRETE RESORT, Mishima",
                "About CONCRETE RESORT: a relaxed monthly DJ event at SHAKE&BAKE 3F, Mishima, since November 2024. Third Sunday monthly 15:00-21:00, hosted by Nakkason and Noby, free entrance, donations welcome.",
                body)

def events_index(lang):
    prefix = "/en" if lang == "en" else ""
    if lang == "ja":
        body = header("ja", "開催アーカイブ", "2024年11月の初回からの開催記録。", "ENTRANCE FREE / DONATION WELCOME")
        body += f'<main><div class="wrap">{event_rows("ja")}<p class="note">原則毎月第3日曜15:00–21:00、SHAKE&amp;BAKE 3F。特別回・変更はInstagramで告知します。</p></div></main>' + footer("ja")
        return page("ja", "/events/", "開催アーカイブ | CONCRETE RESORT",
                    "CONCRETE RESORT（三島・SHAKE&BAKE 3F）の過去の開催回一覧。原則毎月第3日曜15:00–21:00、エントランスフリー、ドネーション歓迎。", body)
    body = header("en", "ARCHIVE", "Every edition since November 2024.", "ENTRANCE FREE / DONATION WELCOME")
    body += f'<main><div class="wrap">{event_rows("en")}<p class="note">In principle the third Sunday monthly, 15:00–21:00 at SHAKE&amp;BAKE 3F. Special editions are announced on Instagram.</p></div></main>' + footer("en")
    return page("en", "/en/events/", "Archive | CONCRETE RESORT",
                "Archive of CONCRETE RESORT editions at SHAKE&BAKE 3F, Mishima. Third Sunday monthly, 15:00-21:00, free entrance, donations welcome.", body)

def event_page(e, lang):
    d = date.fromisoformat(e["date"])
    title = e.get("title", "CONCRETE RESORT")
    prefix = "/en" if lang == "en" else ""
    if lang == "ja":
        wk = WEEK_JA[d.weekday()]
        note = e.get("note_ja", "")
        tt = ""
        if e.get("timetable"):
            tt = "<h2>タイムテーブル</h2><table>" + "".join(
                f"<tr><th>{esc(t)}</th><td>{esc(n)}</td></tr>" for t, n in e["timetable"]) + "</table>"
        body = header("ja", esc(title), f"{e['date']}（{wk}）{disp_time(e)} ／ SHAKE&amp;BAKE 3F",
                      "ENTRANCE FREE / DONATION WELCOME")
        body += f"""<main><div class="wrap">
<p>{e['date']}（{wk}）{disp_time(e)}、三島・SHAKE&amp;BAKE 3Fで開催{('された' if d < date.today() else 'される')}DJイベント「{esc(title)}」。ソファでのんびりお酒を飲むイベントです。{esc(note)}</p>
<table>
<tr><th>日時</th><td>{e['date']}（{wk}）{disp_time(e)}</td></tr>
<tr><th>会場</th><td>SHAKE&amp;BAKE — グリッドビルの3階<br>{VENUE['address']}</td></tr>
<tr><th>アクセス</th><td>伊豆箱根鉄道駿豆線・三島広小路駅から徒歩約4分</td></tr>
<tr><th>料金</th><td>エントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）、キャッシュオン</td></tr>
<tr><th>予約</th><td>不要</td></tr>
<tr><th>出演</th><td>{esc(guests_text(e,'ja'))}</td></tr>
<tr><th>ホスト</th><td>Nakkason、Noby</td></tr>
</table>
{tt}
<p>Instagram告知: {' / '.join(f'<a href="{u}">{u}</a>' for u in e['instagram'])}</p>
<p><a href="/events/">開催アーカイブへ戻る</a></p>
</div></main>""" + footer("ja")
        desc = f"{title} {e['date']} {disp_time(e)} 三島・SHAKE&BAKE 3F。エントランスフリー、ドネーション歓迎、予約不要。出演: {guests_text(e,'ja')}"
    else:
        wk = WEEK_EN[d.weekday()]
        note = e.get("note_en", "")
        tt = ""
        if e.get("timetable"):
            tt = "<h2>TIMETABLE</h2><table>" + "".join(
                f"<tr><th>{esc(t)}</th><td>{esc(n)}</td></tr>" for t, n in e["timetable"]) + "</table>"
        body = header("en", esc(title), f"{e['date']} ({wk}) {disp_time(e)} / SHAKE&amp;BAKE 3F",
                      "ENTRANCE FREE / DONATION WELCOME")
        body += f"""<main><div class="wrap">
<p>{esc(title)} at SHAKE&amp;BAKE 3F, Mishima, on {e['date']} ({wk}) {disp_time(e)}. A relaxed DJ event: lounge on the sofa with drinks and BGM. {esc(note)}</p>
<table>
<tr><th>When</th><td>{e['date']} ({wk}) {disp_time(e)}</td></tr>
<tr><th>Venue</th><td>SHAKE&amp;BAKE — 3rd floor of the Grid Building<br>{VENUE['address_en']}</td></tr>
<tr><th>Access</th><td>About a 4-minute walk from Mishima-Hirokoji Station</td></tr>
<tr><th>Price</th><td>Entrance Free / Donation Welcome, pay-as-you-go drinks</td></tr>
<tr><th>Reservation</th><td>Not required</td></tr>
<tr><th>Lineup</th><td>{esc(guests_text(e,'en'))}</td></tr>
<tr><th>Hosts</th><td>Nakkason and Noby</td></tr>
</table>
{tt}
<p>Instagram announcement: {' / '.join(f'<a href="{u}">{u}</a>' for u in e['instagram'])}</p>
<p><a href="/en/events/">Back to archive</a></p>
</div></main>""" + footer("en")
        desc = f"{title} on {e['date']} {disp_time(e)} at SHAKE&BAKE 3F, Mishima. Free entrance, donations welcome, no reservation. Lineup: {guests_text(e,'en')}"
    return page(lang, f"{prefix}/events/{e['date']}/", f"{title} {e['date']} | CONCRETE RESORT",
                desc, body, event_jsonld(e, lang))

def write(path, content):
    p = OUT / path.lstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    urls = ["/", "/en/", "/about/", "/en/about/", "/events/", "/en/events/"]
    write("index.html", top_ja())
    write("en/index.html", top_en())
    write("about/index.html", about_page("ja"))
    write("en/about/index.html", about_page("en"))
    write("events/index.html", events_index("ja"))
    write("en/events/index.html", events_index("en"))
    for e in events:
        write(f"events/{e['date']}/index.html", event_page(e, "ja"))
        write(f"en/events/{e['date']}/index.html", event_page(e, "en"))
        urls += [f"/events/{e['date']}/", f"/en/events/{e['date']}/"]
    write("404.html", page("ja", "/404.html", "404 | CONCRETE RESORT", "ページが見つかりません。",
                           header("ja", "404", "ページが見つかりません。", "ENTRANCE FREE / DONATION WELCOME")
                           + '<main><div class="wrap"><p><a href="/">トップへ戻る</a></p></div></main>' + footer("ja")))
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
             f"- Instagram: {IG}", f"- 公式サイト: {BASE}/", f"- 開催アーカイブ: {BASE}/events/",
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
