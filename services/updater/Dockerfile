# 自動更新 (.env の COMPOSE_PROFILES=auto-update で有効にしたときだけ使う)。
FROM alpine:3.25

WORKDIR /workspace
# サーバに buildx や compose が無くても、同じ手順で組み立てられるようにする
RUN apk --no-cache add python3 git docker-cli docker-cli-compose docker-cli-buildx

COPY src/ .
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/workspace
CMD ["python3", "/workspace/self_update_watch.py"]
