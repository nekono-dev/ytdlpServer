#!/bin/bash
# 自動更新 (services/updater) を、本物のコンテナで確かめる。検証用のサーバで、このリポジトリの写しから実行する。
# 手元に配布元の Git と偽の CI の応答を立て、専用のプロジェクト名と空いているポートを使う。終わったら片付ける。
#   KEEP=1 tests/self-update-smoke.sh   片付けずに残す
set -euo pipefail
source_dir=$(cd "$(dirname "$0")/.." && pwd)
project=ytdlpsmoke
root=$(mktemp -d)
work=$root/work
pot=brainicism/bgutil-ytdlp-pot-provider
proxy=tecnativa/docker-socket-proxy
gateway=$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}')

cleanup() {
  local code=$?
  if [ "$code" != 0 ]; then echo "--- 失敗。記録:"; compose logs --no-color --tail 80 updater || true; cat "$work/.git/ytdlp-updater/state.json" || true; fi
  if [ -n "${KEEP:-}" ]; then echo "残しました: $root"; return; fi
  docker rm -f $project-self-update >/dev/null 2>&1 || true
  compose --profile auto-update down --volumes --rmi local --timeout 5 >/dev/null 2>&1 || true
  docker rm -f $project-registry >/dev/null 2>&1 || true
  docker image rm $project-bad "$registry/insight" "$registry/redis:8" "$registry/pot-provider" "$registry/docker-proxy" >/dev/null 2>&1 || true
  docker images --filter "reference=ytdlp-self-update/$project-*" --format '{{.Repository}}:{{.Tag}}' | xargs -r docker image rm >/dev/null || true
  [ -z "${server:-}" ] || kill "$server" 2>/dev/null || true
  sudo rm -rf "$root"
}
registry=""
trap cleanup EXIT

compose() { (cd "$work" && docker compose -p $project "$@"); }
git_() { git -c user.name=smoke -c user.email=smoke@localhost "$@"; }
say() { echo "== $*"; }
die() { echo "NG $*" >&2; exit 1; }
id() { docker inspect --format '{{.Id}}' "$(compose ps -a -q "$1")"; }
image() { docker inspect --format '{{.Image}}' "$(compose ps -a -q "$1")"; }
state() { sudo python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2], ""))' "$work/.git/ytdlp-updater/state.json" "$1" 2>/dev/null || true; }
release() { git_ -C "$root/dev" commit -qam "$1"; git_ -C "$root/dev" push -q origin main; git -C "$root/origin.git" update-server-info; git -C "$root/dev" rev-parse HEAD; }
wait_for() {  # wait_for <説明> <秒> <コマンド...>
  local what=$1 limit=$2 start=$SECONDS; shift 2
  until "$@"; do [ $((SECONDS - start)) -lt "$limit" ] || die "$what ($limit 秒待った)"; sleep 2; done
  echo "OK $what ($((SECONDS - start)) 秒)"
}
is() { [ "$(state "$1")" = "$2" ]; }
last_has() { state last | grep -q -- "$1"; }

say 準備
mkdir "$root/dev"
tar -C "$source_dir" --exclude=./.git --exclude=./node_modules --exclude=./.venv --exclude=./.env -cf - . | tar -C "$root/dev" -xf -
git init -q --bare -b main "$root/origin.git"
git_ -C "$root/dev" init -q -b main
git_ -C "$root/dev" add -A
git_ -C "$root/dev" commit -qm first
git_ -C "$root/dev" remote add origin "$root/origin.git"
git_ -C "$root/dev" push -q origin main
git -C "$root/origin.git" update-server-info
git clone -q "$root/origin.git" "$work"
git -C "$work" remote set-url origin https://github.com/example/ytdlpServer.git

# 配布元のファイルと、CI の応答 (ファイル ci の中身を結果として返す)
echo success >"$root/ci"
python3 - "$root" "$gateway" >"$root/port" 2>/dev/null <<'PY' &
import functools, http.server, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self.path.startswith("/repos/"):
            return super().do_GET()
        body = json.dumps({"workflow_runs": [{"status": "completed", "conclusion": (root / "ci").read_text().strip()}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
server = http.server.ThreadingHTTPServer((sys.argv[2], 0), functools.partial(Handler, directory=str(root)))
print(server.server_port, flush=True)
server.serve_forever()
PY
server=$!
until [ -s "$root/port" ]; do sleep 0.2; done

# 外部のイメージの配布元
docker run -d --name $project-registry -p 127.0.0.1::5000 registry:2 >/dev/null
registry=$(docker port $project-registry 5000)
publish() { docker tag "$1" "$registry/$2"; docker push -q "$registry/$2" >/dev/null; docker image rm "$registry/$2" >/dev/null 2>&1 || true; }
docker pull -q alpine:3.25 >/dev/null; docker pull -q redis:8.4 >/dev/null
docker pull -q $pot >/dev/null; docker pull -q $proxy >/dev/null
publish $pot pot-provider
publish $proxy docker-proxy
publish alpine:3.25 insight
publish redis:8.4 redis:8

mkdir "$root/video"
sed -i "s#- /mnt:/download#- $root/video:/download#" "$work/docker-compose.yml"
sed -i '/ports:/{N;/5000:5000/d}' "$work/docker-compose.yml"
cp "$source_dir/tests/self-update-smoke.override.yml" "$work/docker-compose.override.yml"
echo docker-compose.override.yml >>"$work/.git/info/exclude"
cat >"$work/.env" <<ENV
COMPOSE_PROFILES=auto-update
SMOKE_URL=http://$gateway:$(cat "$root/port")
SMOKE_REGISTRY=$registry
SMOKE_SECRET=do-not-print
ENV

say 起動
compose up -d --build >"$root/up.log" 2>&1 || { tail -30 "$root/up.log"; die 起動; }
wait_for "確認役が最新とみなす" 60 sh -c "cd $work && docker compose -p $project logs updater | grep -q main.の最新です"
wait_for "最初の、外部のイメージの確認" 900 last_has 外部のイメージ
state last
compose exec -T redis redis-cli hset ytdlp:jobs:completed:keep url x >/dev/null
declare -A before; for s in api dispatcher browser web updater redis pot-provider docker-proxy; do before[$s]=$(id $s); done

say "更新の成功（共用のコード・web・updater を変える）"
echo "# smoke" >>"$root/dev/services/common/store.py"
echo "<!-- smoke -->" >>"$root/dev/services/web/src/index.html"
echo "# smoke" >>"$root/dev/services/updater/src/self_update_state.py"
# 解析中の記録を置き、消すまで入れ替えないことを見る
compose exec -T redis redis-cli hset ytdlp:intakes:busy status probing >/dev/null
good=$(release good)
wait_for "解析が終わるのを待つ" 600 sh -c "docker logs $project-self-update 2>&1 | grep -q 終わるのを待っています"
sleep 15
[ "$(id api)" = "${before[api]}" ] || die "待たずに入れ替えた"
compose exec -T redis redis-cli del ytdlp:intakes:busy >/dev/null
wait_for "更新の成功" 300 is deployed "$good"
for s in api dispatcher browser web updater; do [ "$(id $s)" != "${before[$s]}" ] || die "$s が新しくなっていない"; done
for s in redis pot-provider docker-proxy; do [ "$(id $s)" = "${before[$s]}" ] || die "関係しない $s も作り直された"; done
[ "$(compose exec -T redis redis-cli hget ytdlp:jobs:completed:keep url)" = x ] || die "記録が消えた"
grep -q "$root/video:/download" "$work/docker-compose.yml" || die "保存先が消えた"
[ -z "$(find "$work/services" "$work/.git" -path "$work/.git/ytdlp-updater" -prune -o ! -user "$(whoami)" -print -quit)" ] || die "持ち主が変わった"
wait_for "新しい確認役のログに結果が残る" 60 sh -c "cd $work && docker compose -p $project logs updater | grep -q 更新に成功しました"
[ "$(compose ps -q api | wc -l)" = 1 ] || die "コンテナが重なった"

say "CI の失敗では取り込まない"
echo failure >"$root/ci"
echo "RUN exit 1" >>"$root/dev/services/web/Dockerfile"
bad=$(release bad-build)
sleep 15
[ "$(git -C "$work" rev-parse HEAD)" = "$good" ] || die "CI の失敗した版を取り込んだ"

say ビルドの失敗
echo success >"$root/ci"
api=$(id api)
wait_for "失敗の記録" 300 is failed_commit "$bad"
[ "$(git -C "$work" rev-parse HEAD)" = "$good" ] || die "作業フォルダが戻っていない"
[ "$(id api)" = "$api" ] || die "ビルドの失敗でコンテナが替わった"

say 起動の失敗からの復旧
sed -i '$d' "$root/dev/services/web/Dockerfile"
browser=$(id browser); web=$(id web)
echo 'raise SystemExit("smoke")' >"$root/dev/services/api/src/main.py"
bad=$(release bad-start)
wait_for "失敗の記録" 600 is failed_commit "$bad"
[ "$(id browser) $(id web)" = "$browser $web" ] || die "api だけの変更で、browser か web も作り直された"
[ "$(image api)" = "$(docker image inspect --format '{{.Id}}' $project-api)" ] || die "api のイメージが戻っていない"
compose exec -T web wget -q -O /dev/null http://127.0.0.1/jobs || die "元の版が応答しない"
[ "$(compose exec -T redis redis-cli hget ytdlp:jobs:completed:keep url)" = x ] || die "記録が消えた"

say 途中で強制的に止めた後の復旧
git_ -C "$root/dev" checkout -q "$good" -- services/api/src/main.py
echo "# smoke 2" >>"$root/dev/services/common/store.py"
# 動いている印 (リース) を付け、dispatcher が中断とみなさないようにする
compose exec -T redis redis-cli set ytdlp:workers:smoke 1 >/dev/null
compose exec -T redis redis-cli hset ytdlp:jobs:in_progress:busy url x worker_id smoke >/dev/null
last=$(release last)
wait_for "ダウンロードが終わるのを待つ" 600 sh -c "docker logs $project-self-update 2>&1 | grep -q 終わるのを待っています"
docker kill $project-self-update >/dev/null
compose exec -T redis redis-cli del ytdlp:jobs:in_progress:busy ytdlp:workers:smoke >/dev/null
wait_for "やり直して成功する" 600 is deployed "$last"
grep -q "$root/video:/download" "$work/docker-compose.yml" || die "保存先が消えた"

say "外部のイメージ（redis は 8.4 から 8 の最新へ。insight は起動しない版へ）"
docker pull -q redis:8 >/dev/null
publish redis:8 redis:8
printf 'FROM alpine:3.25\nENTRYPOINT ["false"]\n' | docker build -q -t $project-bad - >/dev/null
publish $project-bad insight
for s in $pot:pot-provider $proxy:docker-proxy; do   # 中身は同じで、ID だけが違う新版
  printf "FROM ${s%:*}\nLABEL smoke=2\n" | docker build -q -t $project-bad - >/dev/null
  publish $project-bad "${s#*:}"
done
redis=$(image redis); insight=$(image redis-insight); web=$(id web); browser=$(id browser)
api=$(image api); potid=$(image pot-provider); proxyid=$(image docker-proxy)
sudo sed -i 's/"images_checked_at": [0-9.]*/"images_checked_at": 0/' "$work/.git/ytdlp-updater/state.json"
wait_for "外部のイメージの更新が終わる" 900 last_has "redis-insight は失敗して"
state last
[ "$(image redis)" != "$redis" ] || die "redis が新しくなっていない"
[ "$(image redis-insight)" = "$insight" ] || die "insight が戻っていない"
[ "$(id web) $(id browser)" = "$web $browser" ] || die "関係しない web か browser が作り直された"
[ "$(image pot-provider)" != "$potid" ] || die "pot-provider が新しくなっていない"
[ "$(image api)" != "$api" ] || die "追加部品の入った api が作り直されていない"
[ "$(image docker-proxy)" != "$proxyid" ] || die "docker-proxy が新しくなっていない"
compose exec -T api python3 -c 'import urllib.request as u; print("pot-provider:", u.urlopen("http://pot-provider:4416/ping").read().decode())'
compose exec -T api pip3 list 2>/dev/null | grep -i bgutil
[ "$(compose exec -T redis redis-cli hget ytdlp:jobs:completed:keep url)" = x ] || die "redis の更新で記録が消えた"
compose exec -T web wget -q -O /dev/null http://127.0.0.1/jobs || die "更新の後に応答しない"

say "redis が起動しない版（データが戻ること）"
printf 'FROM redis:8\nENTRYPOINT ["false"]\n' | docker build -q -t $project-bad - >/dev/null
publish $project-bad redis:8
redis=$(image redis)
sudo sed -i 's/"images_checked_at": [0-9.]*/"images_checked_at": 0/' "$work/.git/ytdlp-updater/state.json"
wait_for "redis を元に戻す" 600 last_has "redis は失敗して"
[ "$(image redis)" = "$redis" ] || die "redis が戻っていない"
[ "$(compose exec -T redis redis-cli hget ytdlp:jobs:completed:keep url)" = x ] || die "戻した後に記録が消えた"
compose exec -T web wget -q -O /dev/null http://127.0.0.1/jobs || die "戻した後に応答しない"

say 秘密がログに出ない
! compose logs --no-color updater | grep -q do-not-print || die ".env の値がログに出た"

say 止める手順
sed -i /COMPOSE_PROFILES/d "$work/.env"
compose rm -sf updater >/dev/null 2>&1 || true
compose --profile auto-update rm -sf updater >/dev/null
[ -z "$(docker ps -aq --filter "name=$project-updater")" ] || die "確認役が残った"
compose up -d >/dev/null 2>&1
[ -z "$(docker ps -aq --filter "name=$project-updater")" ] || die "確認役がまた動いた"
echo "すべて成功"
