#!/usr/bin/env bash
# 責務: ランディングページを gh-pages ブランチへ配置する。GitHub Pages はこのブランチの
# ルートを公開する。ルートが本番、pr-preview/pr-<番号>/ がプルリクエストごとのプレビュー。
#
# 使い方:
#   publish-landing.sh production <配置元のフォルダ>
#   publish-landing.sh preview <プルリクエストの番号> <配置元のフォルダ>
#   publish-landing.sh cleanup <プルリクエストの番号>
#
# production は v* タグのとき (ci.yml) と、手動の実行 (landing-deploy.yml) で呼ぶ。preview と cleanup は
# pr-preview/pr-<番号>/ の外に触れないので、本番のルートを書き換えられない。
#
# リンクカード (og:url / og:image / twitter:image) の絶対URLは、配置先に
# 合わせて書き換える。index.html には本番のURLが書いてあるため、そのまま
# プレビューへ置くと og:image が本番にまだ無い絵を指してカードの絵が出ない。
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mode="${1:-}"
case "$mode" in
  production)
    source_dir="${2:?配置元のフォルダが要ります}"
    dest="."
    message="ランディングページを公開する"
    ;;
  preview|cleanup)
    pr="${2:?プルリクエストの番号が要ります}"
    case "$pr" in
      *[!0-9]*|"") echo "ERROR: プルリクエストの番号が不正です: $pr" >&2; exit 1 ;;
    esac
    dest="pr-preview/pr-$pr"
    if [ "$mode" = preview ]; then
      source_dir="${3:?配置元のフォルダが要ります}"
      message="PR #$pr のランディングページのプレビューを配置する"
    else
      message="PR #$pr のランディングページのプレビューを消す"
    fi
    ;;
  *)
    echo "ERROR: 使い方は production / preview / cleanup のいずれかです" >&2
    exit 1
    ;;
esac

if [ "$mode" != cleanup ]; then
  source_dir="$(cd "$source_dir" && pwd)"
  if [ ! -f "$source_dir/index.html" ]; then
    echo "ERROR: $source_dir に index.html がありません" >&2
    exit 1
  fi
fi

: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY が要ります}"
: "${GH_TOKEN:?GH_TOKEN が要ります}"
remote="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
pages="$work/gh-pages"

if git ls-remote --exit-code --heads "$remote" gh-pages >/dev/null 2>&1; then
  git clone --quiet --branch gh-pages --single-branch --depth 1 "$remote" "$pages"
else
  # 最初の 1 回だけ、履歴の無い gh-pages を作る
  git init --quiet "$pages"
  git -C "$pages" checkout --quiet --orphan gh-pages
  git -C "$pages" remote add origin "$remote"
fi

cd "$pages"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

case "$mode" in
  production)
    # ルートだけを入れ替える。pr-preview/ は残す
    find . -mindepth 1 -maxdepth 1 ! -name .git ! -name pr-preview -exec rm -rf {} +
    cp -a "$source_dir/." .
    ;;
  preview)
    rm -rf "$dest"
    mkdir -p "$dest"
    cp -a "$source_dir/." "$dest/"
    ;;
  cleanup)
    rm -rf "$dest"
    ;;
esac

if [ "$mode" != cleanup ]; then
  # リンクカードのURLを配置先に合わせ、絵のURLに内容ハッシュの版を付ける。
  # メタタグの欠落や書き間違いがあると失敗して止まる
  owner="${GITHUB_REPOSITORY%%/*}"
  repo="${GITHUB_REPOSITORY##*/}"
  production_base="https://${owner}.github.io/${repo}/"
  if [ "$mode" = production ]; then
    destination_base="$production_base"
    placed_index="index.html"
  else
    destination_base="${production_base}${dest}/"
    placed_index="$dest/index.html"
  fi
  python3 "$script_dir/rewrite-landing-card-urls.py" \
    "$placed_index" "$production_base" "$destination_base"
fi
# Jekyll の処理を通さず、そのまま公開する
touch .nojekyll

git add -A
if git diff --cached --quiet; then
  echo "変更が無いため、配置しません"
  exit 0
fi
git commit --quiet -m "$message"

# ほかの実行が先に gh-pages へ push していたら、その上に載せ直してやり直す
for attempt in 1 2 3 4 5; do
  if git push --quiet origin gh-pages; then
    echo "gh-pages へ配置しました: $message"
    exit 0
  fi
  echo "push できませんでした。最新の gh-pages の上に載せ直します ($attempt/5)"
  git fetch --quiet origin gh-pages
  git rebase --quiet origin/gh-pages
done
echo "ERROR: gh-pages へ push できませんでした" >&2
exit 1
