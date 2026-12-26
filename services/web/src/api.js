// サーバの呼び出し。失敗は、画面に出せる文の Error にする。
import { t } from "./i18n.js";

// api が返す英語の理由のうち、利用者が直せるもの
const REASONS = [
  [/Option (\S+) is not allowed.*auth_profile/, "{0} は使えません。代わりにサイトの設定からログインしてください。"],
  [/Option (\S+) is not allowed/, "{0} は使えません。"],
  [/Option (\S+) requires a value/, "{0} には値が必要です。"],
  [/Option (\S+) is written in an unsupported form/, "{0} は、値との間を空白で区切って書いてください。"],
  [/does not belong to any option/, "オプションに余分な語があります。値に空白は使えません。"],
  [/Domain '(.*)' is not a host name/, "「{0}」はドメインの形ではありません。example.com のように書いてください。"],
  [/module step (\d+): (.*)/, "モジュールの {0} 番目に誤りがあります: {1}"],
  [/module is not valid JSON \(line (\d+)\)/, "モジュールの {0} 行目付近が、JSON の形になっていません。"],
  [/module (?:must|has|version|steps|is)\b.*/, "モジュールに誤りがあります: {0}"],
  [/job is not finished/, "もう一度実行されているため、消せませんでした。"],
  [/savedir must not be only dots/, "保存先に、点だけの名前は使えません。"],
  [/savedir must not be/, "保存先に「.」と「..」は使えません。"],
];
function translate(message) {
  for (const [pattern, text] of REASONS) {
    const hit = message.match(pattern);
    if (hit) return t(text, ...(hit.length > 1 ? hit.slice(1) : hit));
  }
  return t(message);
}

/** options は fetch への追加の指定。認証の期限切れなら、Error に expired が付く。 */
export async function api(method, path, body, options) {
  let r;
  try {
    // Cloudflare Access の期限が切れると、別のホストの認証画面へ転送される。たどらずに見分ける
    r = await fetch(path, { method, redirect: "manual", headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined, ...options });
  } catch { throw new Error(t("サーバにつながりません。")); }
  if (r.type === "opaqueredirect") throw Object.assign(new Error(t("認証の期限が切れました。ページを読み込み直してください。")), { expired: true });
  const data = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(data?.message ? translate(data.message) : t("エラー ({0})", r.status)), { status: r.status });
  return data;
}
