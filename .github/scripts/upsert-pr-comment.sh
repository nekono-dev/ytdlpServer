#!/usr/bin/env bash
# 責務: プルリクエストのコメントを、目印の付いた 1 件だけに保つ。
# 同じ目印のコメントがあれば書き換え、無ければ作る。コメントを増やさない。
#
# 使い方: upsert-pr-comment.sh <プルリクエストの番号> <目印> <本文のファイル>
# 本文のどこかに <!-- <目印> --> を入れておくこと。
set -euo pipefail

pr="${1:?プルリクエストの番号が要ります}"
marker="${2:?目印が要ります}"
body_file="${3:?本文のファイルが要ります}"

: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY が要ります}"
: "${GH_TOKEN:?GH_TOKEN が要ります}"

payload="$(mktemp)"
trap 'rm -f "$payload"' EXIT
python3 -c 'import json,sys; json.dump({"body": open(sys.argv[1]).read()}, open(sys.argv[2], "w"))' \
  "$body_file" "$payload"

comment_id="$(
  gh api "repos/$GITHUB_REPOSITORY/issues/$pr/comments" --paginate \
    --jq ".[] | select(.body | contains(\"<!-- $marker -->\")) | .id" | head -n 1
)"

if [ -n "$comment_id" ]; then
  gh api --method PATCH "repos/$GITHUB_REPOSITORY/issues/comments/$comment_id" \
    --input "$payload" --jq .html_url
else
  gh api --method POST "repos/$GITHUB_REPOSITORY/issues/$pr/comments" \
    --input "$payload" --jq .html_url
fi
