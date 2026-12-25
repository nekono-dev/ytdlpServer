// サーバの呼び出し。失敗は、画面に出せる文の Error にする。

// api が返す英語の理由のうち、利用者が直せるもの
const REASONS = [
  [/Option (\S+) is not allowed.*auth_profile/, "$1 は使えません。代わりにサイトの設定からログインしてください。"],
  [/Option (\S+) is not allowed/, "$1 は使えません。"],
  [/Option (\S+) requires a value/, "$1 には値が必要です。"],
  [/Option (\S+) is written in an unsupported form/, "$1 は、値との間を空白で区切って書いてください。"],
  [/does not belong to any option/, "オプションに余分な語があります。値に空白は使えません。"],
  [/Domain '(.*)' is not a host name/, "「$1」はドメインの形ではありません。example.com のように書いてください。"],
  [/savedir must not be/, "保存先に「.」と「..」は使えません。"],
];
function translate(message) {
  const hit = REASONS.find(([p]) => p.test(message));
  return hit ? message.match(hit[0])[0].replace(...hit) : message;
}

export async function api(method, path, body) {
  let r;
  try {
    // Cloudflare Access の期限が切れると、別のホストの認証画面へ転送される。たどらずに見分ける
    r = await fetch(path, { method, redirect: "manual", headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined });
  } catch { throw new Error("サーバにつながりません。"); }
  if (r.type === "opaqueredirect") throw new Error("認証の期限が切れました。ページを読み込み直してください。");
  const data = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(translate(data?.message || `エラー (${r.status})`)), { status: r.status });
  return data;
}
