#!/usr/bin/env python3
"""Instagram新規投稿から開催回を抽出して events.json を更新する補助スクリプト。

設計方針:
- 投稿の取得は Muse の instagram-cli（連携済み @concrete_resort）経由。
  このスクリプト自体は「取得済みJSONの解析・確度判定・events.json更新・再生成」だけを担当し、
  認証情報は一切扱わない。定期実行は Muse の cron エージェントが
  「posts取得 → media-understanding取得 → 本スクリプト実行 → 検証 → deploy」を回す想定。
- 確度判定: キャプションに日付+時間が明記され、フライヤー解析と一致すれば自動公開可。
  片方のみ／不一致／日付なしは data/pending.json に回し、公開せずユーザー確認を待つ。
- キャプション原文は保存・転載しない。抽出した事実（日付・時間・ゲスト名・URL）のみ保持する。

使い方:
  update_from_instagram.py check   # events.jsonに無い投稿URLを data/known_posts.json と照合して表示
  update_from_instagram.py add --date 2027-01-17 --start 15:00 --end 21:00 \
      --guests "A,B" --instagram https://www.instagram.com/p/XXXX/ --confidence caption+flyer
  update_from_instagram.py pending --instagram URL --reason "日付が読み取れない"

料金: 基本はエントランスフリー／ドネーション歓迎だが、有料回があり得る
（有料の場合はフライヤーやキャプションに書かれる）。add の --price（円、
無料=0）/ --donation / --price-note-ja / --price-note-en で登録する。
--price を省略した回は料金不明として扱い、無料とは断定しない。有料と
読み取れた回は自動公開せず pending でユーザー確認に回すこと（cron手順参照）。
"""
import argparse, json, re, subprocess, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from webp_to_svg import webp_bytes_to_svg

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "data/events.json"
PENDING = ROOT / "data/pending.json"
LATEST = ROOT / "data/latest_instagram.json"


def load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def cmd_check(_):
    data = load(EVENTS, {"events": []})
    known = {u for e in data["events"] for u in e.get("instagram", [])}
    print(f"known instagram posts: {len(known)}")
    for u in sorted(known):
        print(u)
    print("新規投稿の検知は instagram-cli posts の結果URLと上記を照合すること。")


def register_flyer(ev, a):
    """フライヤーWebPをbase64埋め込みSVG化して assets/flyers/ に保存し、evに登録する。
    GitHub connectorのsnapshot-pushがテキスト専用のため、画像はSVG形式で持つ。"""
    if not a.flyer_image:
        return
    image = a.flyer_image.read_bytes()
    try:
        svg = webp_bytes_to_svg(image, a.flyer_width, a.flyer_height)
    except ValueError as e:
        sys.exit(str(e))
    image_path = Path("assets/flyers") / f"{ev['date']}.svg"
    destination = ROOT / image_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(svg, encoding="utf-8")
    ev["flyer"] = image_path.as_posix()
    ev["flyer_width"] = a.flyer_width
    ev["flyer_height"] = a.flyer_height


def apply_price(ev, a):
    """料金フィールドを登録する。未指定（None/空）は既存値を変えない。
    price未登録の回は料金不明として生成側で扱われ、無料と断定されない。"""
    if a.price is not None:
        if a.price < 0:
            sys.exit("--price は0以上の円で指定すること（無料=0）。")
        ev["price"] = a.price
    if a.donation is not None:
        if a.donation:
            ev["donation"] = True
        else:
            ev.pop("donation", None)
    if a.price_note_ja:
        ev["price_note_ja"] = a.price_note_ja
    if a.price_note_en:
        ev["price_note_en"] = a.price_note_en


def cmd_add(a):
    if a.confidence not in ("caption+flyer", "caption", "flyer"):
        sys.exit("confidence が不正。確度が低い場合は pending に回すこと。")
    data = load(EVENTS, {"events": [], "unconfirmed": []})
    # Sitemap <lastmod> source: date this edition's page was added/updated (JST).
    today_jst = datetime.now(timezone(timedelta(hours=9))).date().isoformat()
    if any(e["date"] == a.date for e in data["events"]):
        # 同じ開催回の追加投稿はURLだけ追記（重複回を作らない）
        for e in data["events"]:
            if e["date"] == a.date:
                if a.instagram not in e["instagram"]:
                    e["instagram"].append(a.instagram)
                apply_price(e, a)
                register_flyer(e, a)
                e["page_updated"] = today_jst
        print(f"{a.date}: 既存回にInstagram URLを追記")
    else:
        ev = {"date": a.date, "start": a.start, "end": a.end,
              "guests": [g.strip() for g in a.guests.split(",") if g.strip()],
              "instagram": [a.instagram], "confidence": a.confidence,
              "page_updated": today_jst}
        if a.open_decks:
            ev["open_decks"] = True
        if a.title:
            ev["title"] = a.title
        apply_price(ev, a)
        register_flyer(ev, a)
        data["events"].append(ev)
        data["events"].sort(key=lambda e: e["date"])
        print(f"{a.date}: 新規回を追加")
    EVENTS.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    subprocess.run([sys.executable, str(ROOT / "scripts/generate.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/validate.py")], check=True)
    print("生成・検証完了。GitHub connector（push-files）でリポジトリへpushすること。")


def cmd_latest(args):
    url = urlparse(args.instagram)
    match = re.fullmatch(r"/(?:[A-Za-z0-9._]+/)?(p|reel)/([A-Za-z0-9_-]+)/?", url.path)
    if url.scheme != "https" or url.netloc not in ("www.instagram.com", "instagram.com") or not match:
        sys.exit("Instagramの投稿URLを指定してください。")
    posted_on = args.posted_on.isoformat()
    previous = load(LATEST, {})
    if previous and posted_on < previous["posted_on"]:
        sys.exit("現在のトップ画像より古い投稿です。")
    image = args.image.read_bytes()
    try:
        svg = webp_bytes_to_svg(image, args.width, args.height)
    except ValueError as e:
        sys.exit(str(e))
    kind, code = match.groups()
    # GitHub connectorのsnapshot-pushがテキスト専用のため、画像はbase64埋め込みSVGで持つ
    image_path = Path("assets/instagram") / f"{code}.svg"
    destination = ROOT / image_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(svg, encoding="utf-8")
    post = {
        "url": f"https://www.instagram.com/{kind}/{code}/",
        "posted_on": posted_on,
        "image": image_path.as_posix(),
        "width": args.width,
        "height": args.height,
    }
    LATEST.write_text(json.dumps(post, indent=2) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, str(ROOT / "scripts/generate.py")], check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/validate.py")], check=True)


def cmd_pending(a):
    pending = load(PENDING, [])
    pending.append({"instagram": a.instagram, "reason": a.reason})
    PENDING.write_text(json.dumps(pending, ensure_ascii=False, indent=1))
    print("pending に記録。公開せずユーザー確認に回すこと。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    p = sub.add_parser("add"); p.set_defaults(fn=cmd_add)
    p.add_argument("--date", required=True); p.add_argument("--start", required=True)
    p.add_argument("--end", required=True); p.add_argument("--guests", default="")
    p.add_argument("--instagram", required=True); p.add_argument("--confidence", required=True)
    p.add_argument("--open-decks", action="store_true"); p.add_argument("--title", default="")
    p.add_argument("--price", type=int, default=None,
                   help="入場料（円）。無料=0。省略時は料金不明として扱い無料と断定しない")
    p.add_argument("--donation", action=argparse.BooleanOptionalAction, default=None,
                   help="ドネーション歓迎の明記がある場合 --donation、ない場合 --no-donation")
    p.add_argument("--price-note-ja", default="", help="料金補足（例: 1ドリンク付き）")
    p.add_argument("--price-note-en", default="", help="Price note (e.g. Includes one drink)")
    p.add_argument("--flyer-image", type=Path, default=None,
                   help="フライヤー画像（幅800px WebP）。SVG化して assets/flyers/ に保存")
    p.add_argument("--flyer-width", type=int, default=800)
    p.add_argument("--flyer-height", type=int, default=1000)
    p = sub.add_parser("pending"); p.set_defaults(fn=cmd_pending)
    p.add_argument("--instagram", required=True); p.add_argument("--reason", required=True)
    p = sub.add_parser("latest", help="トップ用にアカウントの最新投稿画像を登録")
    p.set_defaults(fn=cmd_latest)
    p.add_argument("--instagram", required=True)
    p.add_argument("--posted-on", required=True, type=date.fromisoformat)
    p.add_argument("--image", required=True, type=Path)
    p.add_argument("--width", required=True, type=int)
    p.add_argument("--height", required=True, type=int)
    args = ap.parse_args()
    args.fn(args)
