// 通知を受け取る手順のページ。版の種類、SSL の状態、PC の値をサーバから読み、要る手順だけを出す。
const all = (selector) => document.querySelectorAll(selector);
const $ = (selector) => document.querySelector(selector);
const only = (selector) => { all("#content > *").forEach((e) => { e.hidden = !e.matches(selector); }); };
const fill = (name, value) => all(`[data-v="${name}"]`).forEach((e) => { e.textContent = value; });

/** Docker 版は、SSL で開いていれば、ホーム画面への追加と通知の有効化だけ。 */
function docker() {
  if (location.protocol !== "https:") { only(".proxy"); return; }
  only(".docker");
  $(".n4").textContent = 1;
  $(".n5").textContent = 2;
  $(".add").textContent = "共有ボタンから「ホーム画面に追加」を選びます。";
  $("a.ssl").remove();
}

function windows({ ssl, ssl_url: url, name, network = {} }) {
  if (!ssl) { only(".off"); return; }
  only(".full");
  fill("name", name ?? "PC の名前");
  $("a.ssl").href = url ?? "";
  if (network.address && network.dhcp === false) {  // 手動で割り当ててあれば、固定は要らない
    $(".manual").remove();
    $(".fixed").hidden = false;
  }
  for (const key of ["address", "mask", "gateway", "dns", "prefix"]) {
    fill(key, network[key] ?? "PC で確認");
    const field = $(`[data-field="${key}"]`);
    if (field) field.textContent = network[key] ?? "";  // 分からない値は、画像の欄を空のままにする
  }
  const missing = ["address", "mask", "gateway", "dns"].some((key) => network[key] == null);
  if (missing && $(".unknown")) $(".unknown").hidden = false;
}

try {
  const r = await fetch("setup/info");
  if (!r.ok) throw new Error(r.status);
  const info = await r.json();
  if (info.platform === "windows") windows(info); else docker();
  $("#content").hidden = false;
} catch { $(".error").hidden = false; }
