# CONCRETE RESORT

ChatGPT / Gemini / Perplexity / Google 等のAI・検索推薦で発見されやすくするための公式サイト。
現行はCloudflare Pages（無料、プロジェクト concrete-resort、https://concrete-resort.pages.dev/ ）で運用。GitHubリポジトリ doingkid/concrete-resort の main ブランチへpushすると自動デプロイされる（build出力 docs/）。旧Cloudflare Workers版は2026-12-11に削除済み。依存ライブラリなし（Python標準ライブラリのみ）。

## 構成

- `data/events.json` — 開催回データ（日付・時間・ゲスト・Instagram URL・抽出確度・料金）。料金は任意フィールド `price`（円、無料=0）/ `donation`（ドネーション歓迎の明記）/ `price_note_ja`・`price_note_en`（補足）で持つ。`price` が無い回は料金不明として扱い、無料と断定しない。オープンデッキ回の参加DJは任意フィールド `open_deck_djs`（Instagramハンドルの配列）で持ち、各回ページに「Open Decks出演」行（英語版は「Open Decks」）として末尾「and more」付きで表示する（記録は網羅でないため。構造化データ・メタ・llms.txtには入れない）。未確定回は `unconfirmed` に分離し公開しない
- `data/brand.json` — ブランドの音楽性・イベントスタイルの一元管理（代表キーワード・日英説明文）。生成時にAbout/トップ本文・メタ・JSON-LD・llms.txtへ反映。音楽性はブランド全体の傾向で、各開催回で全ジャンルがプレイされる意味ではない
- `site.config.json` — ベースURL設定。実URL `https://concrete-resort.pages.dev`（canonical / sitemap / OGP / JSON-LD / 内部リンクはすべてここから生成）
- `scripts/generate.py` — 静的HTML生成（トップ / about / events一覧 / 各回 / 英語版ミラー / sitemap.xml / robots.txt / llms.txt）
- `scripts/update_from_instagram.py` — 新規投稿の取り込み補助（確度判定・重複統合・pending振り分け）
- `scripts/validate.py` — リンク切れ・JSON-LDエンティティ整合（@id参照切れ・必須項目）・canonical/sitemap/robots・必須表記・IndexNowキーファイルの検証
- `scripts/indexnow_notify.py` — IndexNow変更URL通知（下記）
- `scripts/webp_to_svg.py` — WebPをbase64埋め込みSVG（テキスト）に変換。GitHub connectorのsnapshot-pushがUTF-8テキスト専用でバイナリをpushできないため、フライヤー等の画像はこの形式で持つ
- `assets/` — 共通CSS、ローカルフォント、フライヤー。生成時に `docs/assets/` へコピー
- `docs/` — 生成物（Cloudflare Pagesのbuild出力ディレクトリ）
- `docs/_headers` — セキュリティヘッダ（HSTS/CSP等）。`generate.py` が生成するので手編集しない
- ファビコン — `assets/favicon.svg`（512px PNGをbase64埋め込みしたSVG、ロゴの「c」切り抜き・緑背景）が正本。Google検索はSVGファビコン非対応のため、`generate.py` が埋め込みPNGをデコードして `docs/favicon.png` と `docs/apple-touch-icon.png` を書き出す。バイナリPNGはsnapshot pushで運べないため、初回はGitHub Actions再生成（毎日00:17 JST、または手動workflow_dispatch）がdocs/へコミットする

## ページ構成

- `/` トップ（次回開催＝未来回があればそれ、なければ日本時間で当日を含む直近の第3日曜日を「予定」として表示／概要・基本情報／直近アーカイブ／FAQ。ヘッダーナビはHome・About・Archive・FAQ（トップ内アンカー））
- `/about/` CONCRETE RESORTとは（沿革2024年11月開始／ホスト／会場アクセス／楽しみ方）
- `/events/` 全開催回アーカイブ（新しい順）
- `/events/YYYY-MM-DD/` 各回（MusicEvent構造化データ、offersはその回の `price` を反映し料金不明の回では省略、location、organizer、performer。末尾に前の回／次の回・アーカイブへのリンク。パンくずは画面表示とBreadcrumbListで一致）
- 英語版は `/en/` 配下にミラーし hreflang で相互リンク
- `/sitemap.xml`（hreflang付き）`/robots.txt`（検索・回答エンジン系とAI学習系クローラーを区別して全許可）`/llms.txt`

## 構造化データ（エンティティ）

全ページにSchema.org JSON-LDのエンティティグラフを生成します。永続@idで相互参照し、サイト全体で一貫させます。

- Organization `/#organization` — イベントブランド（常設店舗ではないためBarOrPub・営業時間は付けない）。alternateName「コンクリートリゾート」、sameAs公式Instagram、memberはホスト2名
- WebSite `/#website` / Place `/#venue-shake-and-bake`（会場SHAKE&BAKE、住所・座標・会場Instagram）/ Person `/#person-<slug>`（ホスト・各回ゲスト）
- 各回MusicEvent `/events/YYYY-MM-DD/#event`（日時+09:00、会場・主催者・出演者は@id参照、料金はその回の `price`（不明な回はoffers省略、`isAccessibleForFree` は無料回のみtrue）、フライヤー画像、公式告知InstagramをsameAs）
- WebPage/AboutPage/CollectionPage、BreadcrumbList、アーカイブのItemList、トップのFAQPage

新規開催回・出演者は `data/events.json` に追加するだけで、HTML・構造化データ・sitemap・llms.txtが生成時に自動で整合します。JSON-LDを手編集しないこと。音楽性・スタイルは `data/brand.json` で一元管理し、Organizationの `knowsAbout`（音楽性）/`keywords`（スタイル）とWebSiteの `keywords` に反映します（`genre` はOrganization/MusicEventの適用対象外のため使わない）。各回MusicEventにはブランドのジャンル一覧を付けません（毎回全ジャンルがプレイされる誤認を避けるため）。

料金は基本エントランスフリー／ドネーション歓迎（Entrance Free / Donation Welcome）だが、有料回があり得る（有料の場合はフライヤー・キャプションに書かれる）。ブランド全体の文面（トップ・About・FAQ・メタ・llms.txt等）は「基本はエントランスフリー、ドネーション歓迎（回によって有料の場合あり）」と例外を明記し、各回ページ・トップhero・MusicEventはその回の `price` で分岐する。過去23回（2024-11-16〜2026-11-15）はフライヤー全て Entrance Free で `price: 0` 登録済み。`donation` はフライヤーに Donation Welcome が出る2025-10-25以降の回のみ true。予約不要、キャッシュオン。

## IndexNow（変更URL通知）

Bing等の参加検索エンジンへ、追加・変更・削除されたURLだけを即時通知します（公式仕様 https://www.indexnow.org/documentation 準拠、送信先は `https://api.indexnow.org/indexnow` のみ。GoogleはIndexNow非参加）。

- キーは `site.config.json` の `indexnow_key`（公開情報。認証情報ではない）。生成時に所有権確認ファイル `docs/<key>.txt`（本文はキー文字列のみ）が自動出力されるので、再生成で消失しない
- `python3 scripts/indexnow_notify.py` — sitemapのURL一覧と各ページ内容ハッシュを前回通知時の状態と比較し、新規・変更・削除URLだけを通知する。初回は主要ページ（トップ/about/events/英語版/最新開催回）のみ通知し、以降は差分のみ。変更がなければ何も送信しない
- 通知前に公開サイトへの反映（キーファイル取得、ライブsitemapのURL集合一致、変更ページ200・削除ページ非200）を上限付きで待って確認する。一時エラー（429/5xx/ネットワーク）は指数バックオフでリトライし、失敗時は状態を進めないため次回実行で再試行される
- 状態ファイルとログはリポジトリ外に置く（push対象外）:
  - 状態: `~/workspace/goals/concrete-resort/hidden_files/indexnow-state.json`
  - ログ: `~/workspace/goals/concrete-resort/hidden_files/indexnow.log`（日時・URL数・ステータス・対象URLをJSON Linesで記録）
- 自動更新cronでは、push→Cloudflare Pages自動デプロイ→公開確認の後にこのスクリプトを実行する。手動確認は `--dry-run`（送信・状態保存なし）

## ローカル生成・検証

```sh
python3 scripts/generate.py
python3 scripts/validate.py
```

## 開催日が過ぎたときの自動更新

毎日 00:17 JST に GitHub Actions（Refresh public event dates）が最新の main で日英サイトを再生成・検証します。投稿がなくても、開催日を過ぎた確定回はアーカイブへ移ります。次の確定回がなければ毎月第3日曜を「予定」と表示し、開催回を作成したり、時間・出演・料金を確定させたりはしません。仮の日は実績、MusicEvent、sitemapに入りません。正式な告知が入ればそちらを優先します。公開ファイルに差分がある場合だけ通常の main push → Pages デプロイが走ります。スケジュール開始はGitHub側で遅れることがあります。

## トップのInstagram画像

トップのヒーロー画像は、次回開催が決まっていればその回のフライヤーを優先し、なければ `data/latest_instagram.json` の最新投稿画像を表示して元投稿にリンクします。更新時は @concrete_resort の投稿日時で新着を確認し、最新投稿の画像（カルーセルは先頭、動画はカバー）を幅800pxの WebP にして次を実行します。コマンドが base64埋め込みSVG（`assets/instagram/<投稿コード>.svg`）に変換して保存するので、pushはテキストのみで完結します。開催日や次回開催の判定は従来どおり `data/events.json` が担当します。

```sh
python3 scripts/update_from_instagram.py latest \
  --instagram "$post_url" --posted-on "$posted_on" \
  --image "$webp_path" --width "$width" --height "$height"
```

コマンドは画像と投稿情報を保存し、生成・検証まで実行します。Museの新着取得で使う場合は、開催データの確度判定とは別にこのコマンドを実行し、`data/latest_instagram.json`、`assets/instagram/`、`docs/` を同じコミットでpushしてください。

## フライヤー

各回のフライヤーは、その回の公式Instagram告知投稿の画像（カルーセルは先頭）を幅800pxのWebPに軽量化し、`scripts/webp_to_svg.py` でbase64埋め込みSVGに変換して `assets/flyers/YYYY-MM-DD.svg` に保存、`data/events.json` の各回に `flyer` / `flyer_width` / `flyer_height` を登録します（GitHub connectorのsnapshot-pushがテキスト専用のため。表示は通常の `<img>`）。新規回追加時は `update_from_instagram.py add --flyer-image <WebP> --flyer-width 800 --flyer-height 1000` で変換・登録まで自動で行えます。アーカイブのフライヤー欄と各回詳細ページ（日英）に表示され、MusicEvent構造化データの `image` にも入ります。2024-11-16〜2026-11-15の全23回分を掲載済み。`flyer` 未登録の回も、従来どおり開催情報と元のInstagram投稿へのリンクが生成されます。`assets/prints/` の4点は旧方式の名残で現行生成では使いません。`room.webp` は2025年3月22日回のフライヤーに使われた会場写真の一部です。

## デプロイ（現行: Cloudflare Pages）

公開URL: https://concrete-resort.pages.dev/
（Cloudflare Pagesプロジェクト concrete-resort。GitHubリポジトリ doingkid/concrete-resort の main ブランチへpushすると自動デプロイ、build出力 docs/、ビルドコマンドなし。Cloudflare Web Analytics有効）

更新は生成してリポジトリへpushするだけ。認証情報はGitHub connector内にあり、ファイルに書かない。旧GitHub Pages（https://doingkid.github.io/concrete-resort/）は移行期の誘導用。

```sh
python3 scripts/generate.py   # docs/ 再生成
python3 scripts/validate.py   # リンク切れ・JSON-LD・必須表記チェック
# その後 Muse の GitHub connector（push-files）でプロジェクト一式を main へpush
```

## 旧Cloudflare版（削除済み）

旧公開URL https://concrete-resort.ew-smopuim.workers.dev/（Worker名 `concrete-resort`）は2026-12-11にWorkerごと削除済み（404確認済み）。現行の正はCloudflare Pages側のみ。旧Workers用 `scripts/deploy.py` / `wrangler.jsonc` は2026-12-12に削除済み。

残タスク:
- Instagramプロフィールのリンクに公式サイトURLを設定する
- Google Search Console / Bing Webmaster Tools に sitemap.xml を登録する（任意・無料）

有料プラン・独自ドメインは事前承認制（勝手に取得しない）。

## 自動更新の設計（Instagram起点・手作業原則不要）

既存の投稿フローは変更しない。Museのcronエージェントが定期実行（例: 毎日1回）で以下を行う:

1. 連携済みInstagram（@concrete_resort）の `posts` を取得し、`data/events.json` の既知URLと照合して新規投稿を検知
2. 新規投稿についてキャプションと `media-understanding`（フライヤー画像解析）から日付・時間・ゲスト・料金を抽出。料金は Entrance Free / ¥金額 / charge / door / 1drink 等の表記から読み取る（ドリンク価格「¥500〜」等と入場料を混同しない）
3. 確度判定:
   - キャプションとフライヤーで日付・時間が一致 → 自動で `events.json` に追加し公開。その際、投稿のフライヤー画像（カルーセルは先頭）を幅800pxのWebPに軽量化し、`add --flyer-image` でbase64埋め込みSVG（`assets/flyers/YYYY-MM-DD.svg`）化して `flyer` / `flyer_width` / `flyer_height` も登録する。トップ最新投稿画像も `latest` コマンドで同様にSVG化される。画像はすべてテキスト（SVG）としてpushする
   - 料金判定は非対称: フライヤーが Entrance Free でキャプションが無言または無料 → `--price 0`（Donation Welcome 明記があれば `--donation`）で自動公開。どちらか一方でも有料表記（金額）→ 自動公開せず `data/pending.json` に記録し**ユーザー確認**に回す（金額の読み違い・ドリンク価格との混同防止）。フライヤーに料金表記自体がない → `--price` なし（料金不明）で公開し、無料と断定しない。両者で金額が食い違う → pending
   - 片方のみ／不一致／日付が読み取れない → `data/pending.json` に記録し、**公開せずユーザー確認**に回す
   - 既存回と同じ日付の追加投稿は、回を増やさずInstagram URLだけ追記（重複統合）
4. `generate.py` → `validate.py` → GitHubへpush（docs/含む。GitHub connector経由）→ Cloudflare Pages自動デプロイと公開反映を確認 → `scripts/indexnow_notify.py` で変更URLだけをIndexNowへ通知
5. キャプション原文は保存・転載しない（抽出した事実のみ保持）。Instagram APIの429が出たらその回は停止する

cron化に必要なもの:
- GitHub connectorの連携維持（認証はconnector内。トークンの平文保管はしない）
- Muse側のcronジョブ登録（頻度は毎日1回程度で十分。投稿直後に反映したい場合のみ増やす）
- pending発生時のユーザー通知先（このチャット）

## 既知の未確定事項

- 2025年12月・2026年7月はInstagram投稿がなく開催有無を確認できないため、アーカイブに含めていない（`events.json` の `unconfirmed` 参照）
