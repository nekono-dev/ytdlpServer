# 入口。操作画面のファイルを配信し、API とログイン用ブラウザへ中継する。
FROM nginx:alpine

RUN apk add --no-cache openssl

COPY nginx/default.conf /etc/nginx/conf.d/default.conf
COPY src/ /usr/share/nginx/html/
COPY entrypoint.sh /entrypoint.sh
# 画面のファイルは、元の権限によらず nginx が読めるようにする
RUN chmod +x /entrypoint.sh && chmod -R a+rX /usr/share/nginx/html

EXPOSE 80 443

ENTRYPOINT ["/entrypoint.sh"]
