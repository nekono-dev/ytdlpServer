#!/usr/bin/env bash
# 責務: ランディングページ（お試しページを含む）を組み立て、Cloudflare Workers へ配置する。
#
# 使い方:
#   deploy-landing.sh production                         本番へ公開する
#   deploy-landing.sh preview <プルリクエストの番号>     プレビューを配置し、URL を標準出力に書く
#   deploy-landing.sh cleanup <プルリクエストの番号>     プレビューを消す
#
# CLOUDFLARE_API_TOKEN と CLOUDFLARE_ACCOUNT_ID が要る。手元では .env.landing（見本は .env.landing.template）に書く。
# 先に npm ci で wrangler を入れておく。
# production は v* タグのとき (ci.yml) と、手動の実行 (landing-deploy.yml) だけで呼ぶ。
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

production_base="https://ytdlpserver.nlabo.org/"
out="build/landing" # wrangler.jsonc の assets.directory と合わせる

mode="${1:-}"
case "$mode" in
  production) ;;
  preview|cleanup)
    pr="${2:?プルリクエストの番号が要ります}"
    case "$pr" in
      *[!0-9]*) echo "ERROR: プルリクエストの番号が不正です: $pr" >&2; exit 1 ;;
    esac
    ;;
  *) echo "ERROR: 使い方は production / preview / cleanup のいずれかです" >&2; exit 1 ;;
esac

if [ -f .env.landing ]; then
  set -a
  . ./.env.landing
  set +a
fi
: "${CLOUDFLARE_API_TOKEN:?CLOUDFLARE_API_TOKEN が要ります}"
: "${CLOUDFLARE_ACCOUNT_ID:?CLOUDFLARE_ACCOUNT_ID が要ります}"

# リンクカードの URL を配置先に合わせ、絵の URL に内容ハッシュの版を付ける。
# メタタグの欠落や書き間違いがあると、失敗して止まる
rewrite_card() {
  python3 .github/scripts/rewrite-landing-card-urls.py "$out/index.html" "$production_base" "$1"
}

# プレビューを作るか更新し、その URL を返す。wrangler は --json を付けても、JSON の前に
# 進み具合を標準出力へ書く。すべてを記録（標準エラー出力）に残し、「{」だけの行から後を読む
deploy_preview() {
  npx --no-install wrangler preview --name "pr-$pr" --json | tee /dev/stderr |
    sed -n '/^{$/,$p' | jq -er '.preview.urls[0]'
}

case "$mode" in
  production)
    python3 .github/scripts/build-landing.py "$out"
    rewrite_card "$production_base"
    npx --no-install wrangler deploy
    ;;
  preview)
    python3 .github/scripts/build-landing.py "$out"
    # プレビューの URL は配置するまで分からない。一度配置して URL を受け取り、
    # リンクカードをその URL に書き換えてから、もう一度配置する（2 回目は変わったファイルだけが送られる）
    url="$(deploy_preview)"
    url="${url%/}/"
    rewrite_card "$url"
    deploy_preview >/dev/null
    echo "$url"
    ;;
  cleanup)
    npx --no-install wrangler preview delete --name "pr-$pr" --skip-confirmation
    ;;
esac
