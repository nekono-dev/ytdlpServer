// ログインの流れの説明。position (何番目の場面の、どこまで進んだか) から、毎回すべての見た目を決める。戻しても同じ絵になる
(() => {
const L = (ja, en) => (document.documentElement.lang === "en" ? en : ja);
const clamp = (v) => Math.min(1, Math.max(0, v)), seg = (p, a, b) => { const t = clamp((p - a) / (b - a)); return t * t * (3 - 2 * t); };
const steps = () => [
  [L("「ログインする」を押す", "Press “Log in”"), L("実際の画面では、サイトの設定から始めます。", "In the real app, you start from the site's settings.")],
  [L("PCのブラウザがスマホに映る", "Your PC's browser appears"), L("開くのは自分のPCのブラウザです。スマホから、そのまま押して操作できます。", "It is the browser on your own computer. You control it by touching your phone.")],
  [L("IDとパスワードを入れる", "Enter your ID and password"), L("貼り付けのボタンで入力欄が開きます。パスワード管理アプリからも入れられます。", "The paste button opens this card. Your password manager can fill it in.")],
  [L("サイトの欄へ送る", "Send them to the site"), L("サイトの欄を押してから「送る」を押すと、その欄に文字が入ります。", "Touch a field on the site, then press send. The text goes into that field.")],
  [L("ログインできたら「保存」", "Once logged in, press “Save”"), L("ログインした状態だけを自分のPCに残します。パスワードは保存しません。", "Only the logged-in state is kept, on your computer. Your password is not saved.")],
  [L("次からは、URLを送るだけ", "Next time, just send the URL"), L("ログインが必要な動画も、そのまま保存できます。", "Videos that need a login can be saved the same way.")],
];
const WEIGHT = [0.8, 0.8, 1.1, 1.8, 0.9, 0.5], N = WEIGHT.length, still = matchMedia("(prefers-reduced-motion: reduce)");
const svg = (d) => `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const ICON = ["M6 6l12 12M18 6L6 18", "M15 5l-7 7 7 7", "M20 11a8 8 0 1 0-2 6M20 5v6h-6", "M3 7h18v11H3zM7 11h.01M11 11h.01M15 11h.01M8 15h8", "M8 5h8v3H8zM8 6H5v15h14V6h-3", "M5 9l7 7 7-7"];
const ID = "me@example.com", PW = "••••••••••";
let box, $;
function build() {
  const site = L("サンプル動画", "Sample Videos");
  box.innerHTML = `<div class="len"><div class="stage">
<div class="bar"><b>${L("ログインの流れ", "How login works")}</b><button data-x>${L("閉じる", "Close")}</button></div>
<ol>${steps().map(([h, t], i) => `<li><small>${i + 1} / ${N}</small><h2>${h}</h2><p>${t}</p></li>`).join("")}</ol>
<div class="fit"><div class="ph" aria-hidden="true">
<div class="app"><h3><span>‹</span>${site}</h3><div class="box"><div class="r"><div><b>${L("ログイン", "Login")}</b><div class="sub" data-n="state"></div></div><span class="btn" data-n="login"></span></div></div>
<div class="lab">${L("対象のドメイン", "Domains")}</div><div class="in">video.example.com</div><div class="lab">${L("オプション", "Options")}</div><div class="box">${[L("音声だけ保存する", "Save audio only"), L("日本語字幕も保存する", "Save Japanese subtitles too"), L("サムネイルを埋め込む", "Embed the thumbnail")].map((x) => `<div class="r">${x}<span class="sw2"></span></div>`).join("")}</div>
<div class="toast2" data-n="toast">${L("ログインを保存しました（cookie 12 件）。", "Login saved (12 cookies).")}</div></div>
<div class="web" data-n="web"><div class="head2"><i></i>SAMPLE</div><div class="form" ><b style="font-size:20px">${L("ログイン", "Log in")}</b><div class="lab">${L("メールアドレス", "Email")}</div><div class="in" data-n="wid"></div><div class="lab">${L("パスワード", "Password")}</div><div class="in" data-n="wpw"></div><div class="sub2" data-n="go">${L("ログイン", "Log in")}</div></div>
<div class="home" data-n="home"><b>${L("ようこそ", "Welcome")}</b><div class="g">${"<i></i>".repeat(6)}</div></div>
<div class="badge">${site}${L("・残り 9:41", " · 9:41 left")}<span>video.example.com</span></div>
<div class="dock"><div class="card" data-n="card"><div class="lab">${L("ID・メールアドレス", "ID or email")}</div><div class="in" data-n="cid"></div><div class="lab">${L("パスワード", "Password")}</div><div class="in" data-n="cpw"></div><span class="btn go">${L("入力完了・サイトへ送る", "Done, send to the site")}</span></div>
<div class="card send" data-n="send"><span class="btn go" data-n="sid"></span><span class="btn go" data-n="spw"></span><span class="btn">${L("編集", "Edit")}</span></div>
<div class="pill">${ICON.map((d, i) => `<i ${i === 4 ? 'data-n="paste"' : ""}>${svg(d)}</i>`).join("")}<span class="btn go" data-n="save">${L("保存", "Save")}</span></div></div></div>
<div class="tap" data-n="tap"></div></div></div>
<div class="hint">${L("下へスクロール ↓", "Scroll down ↓")}</div><button class="end go" data-x>${L("お試しに戻る", "Back to the demo")}</button><div class="dots" aria-hidden="true">${"<i></i>".repeat(N)}</div></div></div>`;
  $ = Object.fromEntries([...box.querySelectorAll("[data-n]")].map((e) => [e.dataset.n, e]));
  size();
}
function size() {
  const h = box.clientHeight, stage = box.querySelector(".stage"), fit = box.querySelector(".fit");
  stage.style.height = h + "px"; box.querySelector(".len").style.height = h * (1 + WEIGHT.reduce((a, b) => a + b)) + "px";
  const room = innerWidth >= 800 ? 60 : 24; box.style.setProperty("--k", Math.min(1, (fit.clientWidth - 44) / 390, (fit.clientHeight - room) / 600));
  render();
}
const text = (e, v) => { if (e.textContent !== v) e.textContent = v; }, show = (e, v, y = 0) => { e.style.opacity = v; e.style.visibility = v > 0.01 ? "" : "hidden"; e.style.transform = y ? `translateY(${y}px)` : ""; };
function position() { let s = box.scrollTop / box.clientHeight; for (let i = 0; i < N; i++) { if (s < WEIGHT[i] || i === N - 1) return i + Math.min(0.999, s / WEIGHT[i]); s -= WEIGHT[i]; } }
// 押す場所: [押す瞬間, 要素]
const TAPS = [[0.72, "login"], [2.14, "paste"], [3.12, "wid"], [3.29, "sid"], [3.47, "wpw"], [3.65, "spw"], [3.84, "go"], [4.62, "save"]];
function render() {
  let p = position(); const now = Math.floor(p);
  if (still.matches) p = now + [0.6, 0.6, 0.85, 0.72, 0.55, 0.9][now];  // 動きを減らす設定では、場面ごとの 1 枚だけを見せる
  const typed = (v, a, b) => v.slice(0, Math.round(v.length * clamp((p - a) / (b - a)))), after = p >= 4.8;
  box.querySelectorAll("li").forEach((e, i) => show(e, (i ? seg(p, i - 0.03, i + 0.07) : 1) * (i < N - 1 ? 1 - seg(p, i + 0.9, i + 0.97) : 1)));
  box.querySelectorAll(".dots i").forEach((e, i) => e.classList.toggle("on", i === now));
  show(box.querySelector(".hint"), 1); box.querySelector(".hint").style.cssText = `opacity:${1 - seg(p, 0.15, 0.4)}`;
  const end = seg(p, 5.3, 5.6); box.querySelector(".end").style.cssText = `opacity:${end};visibility:${end > 0.01 ? "visible" : "hidden"}`;
  text($.state, after ? L("ログイン済み", "Logged in") : L("ログインなし", "Not logged in")); $.state.classList.toggle("done", after);
  text($.login, after ? L("ログインし直す", "Log in again") : L("ログインする", "Log in"));
  show($.toast, seg(p, 5, 5.15) * (1 - seg(p, 5.3, 5.45)));
  const web = seg(p, 0.85, 1.15) * (1 - seg(p, 4.75, 4.95)); $.web.style.transform = `translateY(${(1 - web) * 101}%)`;
  show($.home, seg(p, 3.9, 4.02));
  const card = seg(p, 2.18, 2.32) * (1 - seg(p, 2.9, 2.98)), send = seg(p, 2.95, 3.03) * (1 - seg(p, 3.74, 3.8));
  $.card.hidden = p >= 2.95 || card < 0.01; $.send.hidden = p < 2.95 || send < 0.01; show($.card, card, (1 - card) * 30); show($.send, send);
  $.paste.classList.toggle("on", p > 2.16 && p < 3.77);
  text($.cid, typed(ID, 2.36, 2.56)); text($.cpw, typed(PW, 2.6, 2.78));
  text($.wid, p > 3.31 ? ID : ""); text($.wpw, p > 3.67 ? PW : ""); $.wid.classList.toggle("on", p > 3.13 && p < 3.48); $.wpw.classList.toggle("on", p > 3.48 && p < 3.85);
  for (const [k, at, a, b] of [["sid", 3.31, L("ID を送る", "Send ID"), L("✓ ID 済み", "✓ ID sent")], ["spw", 3.67, L("パスワードを送る", "Send password"), L("✓ パスワード済み", "✓ Password sent")]]) { text($[k], p > at ? b : a); $[k].classList.toggle("ok", p > at); $[k].classList.toggle("go", p <= at); }
  const tap = TAPS.find(([at]) => Math.abs(p - at) < 0.085);
  if (!tap || still.matches) { $.tap.style.opacity = 0; return; }
  const k = Number(getComputedStyle(box).getPropertyValue("--k")) || 1, r = $[tap[1]].getBoundingClientRect(), o = box.querySelector(".ph").getBoundingClientRect(), d = (p - tap[0]) / 0.085;
  $.tap.style.left = (r.left + r.width / 2 - o.left) / k + "px"; $.tap.style.top = (r.top + r.height / 2 - o.top) / k + "px";
  $.tap.style.opacity = 1 - d * d; $.tap.style.transform = `scale(${d < 0 ? 1 - d * 0.5 : 1 + d * 0.3})`;
}
let from = null;
function shut() { box.hidden = true; from?.focus?.(); }
window.openTour = () => {
  if (!box) { box = document.createElement("section"); box.id = "tour"; box.tabIndex = -1; box.setAttribute("role", "dialog"); box.setAttribute("aria-modal", "true"); document.body.append(box);
    let raf = 0; box.addEventListener("scroll", () => { raf ||= requestAnimationFrame(() => { raf = 0; render(); }); }, { passive: true });
    box.addEventListener("click", (e) => { if (e.target.closest("[data-x]")) history.back(); });
    addEventListener("keydown", (e) => { if (e.key === "Escape" && !box.hidden) { e.stopPropagation(); history.back(); } }, true);
    addEventListener("resize", () => { if (!box.hidden) size(); }); addEventListener("popstate", () => { if (!box.hidden) shut(); }); }
  from = document.activeElement; box.setAttribute("aria-label", L("ログインの流れ", "How login works")); box.hidden = false; build(); box.scrollTop = 0; render(); box.focus();
  history.pushState({ ...history.state }, "");  // 端末の戻る操作で、この説明だけを閉じる
};
})();
