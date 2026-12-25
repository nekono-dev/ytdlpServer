#!/bin/bash
# コンテナを組み立てて起動し、入口（web）から画面・api・browser へ届くことを確かめる。
# HTTP と HTTPS の両方を受ける nginx の構成を使う。ほかの 2 つは、同じイメージを使うため書き方だけを確かめる。
# 終わっても止めない（失敗の記録を読むため）。
set -euo pipefail
cd "$(dirname "$0")/.."

for f in docker-compose*.yml; do docker compose -f "$f" config -q; done
docker compose -f docker-compose.nginx.yml up -d --build

check() {  # check <期待する状態コード> <curl の引数...>
  local want=$1 got=""; shift
  for _ in $(seq 30); do
    got=$(curl -sk -o /dev/null -w '%{http_code}' --max-time 5 "$@" || true)
    [ "$got" = "$want" ] && { echo "OK $want $*"; return; }
    sleep 1
  done
  echo "NG $want のはずが $got: $*" >&2; exit 1
}
check 200 http://localhost:8080/
check 200 https://localhost/
check 200 http://localhost:8080/jobs
check 404 http://localhost:8080/jobs/thumbnails/none.jpg
check 200 http://localhost:8080/login/session
check 405 http://localhost:8080/download
check 403 -X POST -H 'Origin: https://other.example' http://localhost:8080/download
check 403 -H 'Origin: https://other.example' http://localhost:8080/login/ws
