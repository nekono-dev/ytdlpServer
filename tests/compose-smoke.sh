#!/bin/bash
# コンテナを組み立てて起動し、入口（web）から画面・api・browser へ届くことを確かめる。
# HTTP と HTTPS の両方を受ける nginx の構成を使う。ほかの 2 つは、同じイメージを使うため書き方だけを確かめる。
# 終わっても止めない（失敗の記録を読むため）。
set -euo pipefail
cd "$(dirname "$0")/.."

for f in docker-compose*.yml; do docker compose -f "$f" config -q; done
# 自動更新は、指定したときだけ動く。
# 一覧は変数に受けてから調べる。直接 grep -q につなぐと、grep が先に終わったときに docker compose が書き込みに失敗し、
# pipefail により、見つかっても失敗と判定されることがある
for f in docker-compose*.yml; do
  default=$(COMPOSE_PROFILES='' docker compose -f "$f" config --services)
  enabled=$(docker compose -f "$f" --profile auto-update config --services)
  ! grep -qx updater <<<"$default" || { echo "NG $f: updater が既定で動く" >&2; exit 1; }
  grep -qx updater <<<"$enabled" || { echo "NG $f: updater が無い" >&2; exit 1; }
done
compose=(docker compose -f docker-compose.nginx.yml -f tests/compose-smoke.override.yml)
"${compose[@]}" up -d --build
http=http://$("${compose[@]}" port web 80)
https=https://$("${compose[@]}" port web 443)

check() {  # check <期待する状態コード> <curl の引数...>
  local want=$1 got=""; shift
  for _ in $(seq 30); do
    got=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 "$@" || true)
    [ "$got" = "$want" ] && { echo "OK $want $*"; return; }
    sleep 1
  done
  echo "NG $want のはずが $got: $*" >&2; exit 1
}
check 200 "$http/"
check 200 "$https/"
check 200 "$http/jobs"
check 404 "$http/jobs/thumbnails/none.jpg"
check 200 "$http/login/session"
check 200 "$http/push/key"
check 405 "$http/download"
check 403 -X POST -H 'Origin: https://other.example' "$http/download"
check 403 -H 'Origin: https://other.example' "$http/login/ws"
