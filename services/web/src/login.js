// ログイン中の画面。サーバ上のブラウザの映像を表示し、操作を送る。
import { api } from "./api.js";
import { apply, t } from "./i18n.js";

const $ = (id) => document.getElementById(id);
const cv = $("cv"), ctx = cv.getContext("2d"), kbd = $("kbd");
// タッチ端末なら、ページをスマートフォンとして表示し、タッチとして操作を送る
const MOBILE = window.matchMedia("(pointer: coarse)").matches;
const DPR = Math.min(window.devicePixelRatio || 1, 2);
let state = "idle", ws = null, vw = 0, vh = 0;
// 画面の残りの部分 (app.js) への連絡。init() で差し替える
let hooks = { label: (name) => name, running() {}, saved() {}, ended() {} };

const ICONS = {
  close: "M6 6l12 12M18 6L6 18", back: "M15 5l-7 7 7 7", reload: "M20 11a8 8 0 1 0-2 6M20 5v6h-6",
  kbd: "M3 7h18v11H3zM7 11h.01M11 11h.01M15 11h.01M8 15h8", paste: "M8 5h8v3H8zM8 6H5v15h14V6h-3",
  fold: "M5 9l7 7 7-7", unfold: "M5 15l7-7 7 7", ok: "M5 13l4 4 10-11",
};
const icon = (n, size = 22) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${n === "ok" ? 3 : 2}" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[n]}"/></svg>`;
$("pill").innerHTML = [["cancel", "close", "中止"], ["back", "back", "戻る"], ["reload", "reload", "再読み込み"],
  ["kbtn", "kbd", "キーボード"], ["pbtn", "paste", "貼り付け"], ["fold", "fold", "操作をたたむ"]]
  .map(([id, i, label]) => `<button id="${id}" data-label="${label}">${icon(i)}</button>`).join("")
  + '<button id="commit" class="go" data-text="保存"></button>';
$("unfold").innerHTML = icon("unfold");
apply();

// ---- 知らせ: ログイン中は、下に浮かぶ帯で示す ----
let toastTimer = 0;
function toast(text, undo) {
  const box = $("toast"), s = document.createElement("span");
  box.textContent = ""; s.textContent = text; box.append(s);
  if (undo) {
    const b = document.createElement("button");
    b.id = "undo"; b.textContent = t("取り消す"); b.onclick = () => { hideToast(); undo(); }; box.append(b);
  }
  box.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(hideToast, undo ? 8000 : 5000);
}
function hideToast() { clearTimeout(toastTimer); $("toast").hidden = true; $("toast").textContent = ""; }
// サイトに別の操作をしたら、取り消しは別の欄の文字を消しうるため引っ込める
function dropUndo() { if ($("undo")) hideToast(); }

function send(o) {
  if (o.type === "key" && o.key === "Enter") ready = false;  // 決定すると、入力欄が変わりうる
  if (ws && ws.readyState === 1) { ws.send(JSON.stringify(o)); return true; }
  return false;
}

// ---- 表示領域: キーボードの表示で縮んだ分も、リモートの画面サイズに反映する ----
function layout() {
  if ($("run").hidden) return;
  const h = (window.visualViewport ? window.visualViewport.height : window.innerHeight) - $("run").offsetTop;  // 上は時計の分を空ける
  $("run").style.height = h + "px";
  window.scrollTo(0, 0);
  // カードへの入力中にサイトの大きさを変えると、配置が変わって入力欄の選択が外れうる
  if ($("login") && vw) return;
  const w = Math.floor($("run").clientWidth), hh = Math.floor(h);
  if (w < 50 || hh < 50) return;
  cv.style.width = w + "px"; cv.style.height = hh + "px";
  if (w !== vw || hh !== vh) { vw = w; vh = hh; send({ type: "viewport", width: vw, height: vh, dpr: DPR }); }
}
let layoutTimer = null;
function relayout() { clearTimeout(layoutTimer); layoutTimer = setTimeout(layout, 150); }
(window.visualViewport || window).addEventListener("resize", relayout);
window.addEventListener("orientationchange", relayout);

// ---- 画面配信 ----
function hostOf(url) { try { return new URL(url).host; } catch { return ""; } }
function connect() {
  ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/login/ws");
  ws.binaryType = "blob";
  ws.onopen = () => { vw = vh = 0; layout(); };
  ws.onmessage = async (ev) => {
    if (typeof ev.data !== "string") {
      const bmp = await createImageBitmap(ev.data);
      if (cv.width !== bmp.width || cv.height !== bmp.height) { cv.width = bmp.width; cv.height = bmp.height; }
      ctx.drawImage(bmp, 0, 0); bmp.close();
      return;
    }
    const m = JSON.parse(ev.data);
    if (m.type === "url") $("host").textContent = hostOf(m.url);
    else if (m.type === "probe" && m.seq === probeSeq) { probeResult = m.editable; settleTap(); }
  };
  ws.onclose = () => { ws = null; if (state === "running") setTimeout(() => { if (state === "running" && !ws) connect(); }, 1000); };
}

// ---- タッチ・マウス ----
const pts = new Map(); let raf = 0, probeSeq = 0, probeResult = null, mouseDown = false;
// ready: 値を送ってよいか。true=入力欄が押された / false=まだ / null=押した場所の応答待ち
let ready = false, tapFrom = null;
function pos(e) { const r = cv.getBoundingClientRect(); return { x: (e.clientX - r.left) * vw / r.width, y: (e.clientY - r.top) * vh / r.height }; }
function points() { return [...pts.entries()].map(([id, p]) => ({ id, x: p.x, y: p.y })); }
function probe(p) { probeSeq++; probeResult = null; tapFrom = p; send({ type: "probe", seq: probeSeq, x: p.x, y: p.y }); }
function moved(p) { if (tapFrom && Math.hypot(p.x - tapFrom.x, p.y - tapFrom.y) > 10) tapFrom = null; }
// 動かさずに離したときだけ「押した」とみなす。スクロールでは、送ってよいかどうかを変えない
function tapEnd() { if (tapFrom) { tapFrom = null; ready = null; settleTap(); } }
// 埋め込みの枠の中は入力欄か分からない("frame")ため、送れるようにしておく
function settleTap() { if (ready === null && probeResult !== null) { ready = probeResult !== false; if (ready) hideToast(); } }

cv.addEventListener("pointerdown", (e) => {
  e.preventDefault();
  cv.setPointerCapture(e.pointerId);
  dropUndo();
  const p = pos(e);
  if (!MOBILE) {
    mouseDown = true; probe(p); send({ type: "mouse", phase: "down", x: p.x, y: p.y });
    return;
  }
  pts.set(e.pointerId, p);
  if (pts.size === 1) probe(p); else tapFrom = null;
  send({ type: "touch", phase: pts.size === 1 ? "start" : "move", points: points() });
});
cv.addEventListener("pointermove", (e) => {
  if (!MOBILE) {
    const p = pos(e); moved(p);
    if (!raf) raf = requestAnimationFrame(() => { raf = 0; send({ type: "mouse", phase: "move", x: p.x, y: p.y, pressed: mouseDown }); });
    return;
  }
  if (!pts.has(e.pointerId)) return;
  const p = pos(e); moved(p); pts.set(e.pointerId, p);
  if (!raf) raf = requestAnimationFrame(() => { raf = 0; if (pts.size) send({ type: "touch", phase: "move", points: points() }); });
});
function pointerUp(e) {
  if (e.type === "pointercancel") tapFrom = null;
  if (!MOBILE) {
    if (!mouseDown) return;
    mouseDown = false; const p = pos(e);
    send({ type: "mouse", phase: "up", x: p.x, y: p.y });
    tapEnd(); focusByProbe();
    return;
  }
  if (!pts.has(e.pointerId)) return;
  pts.delete(e.pointerId);
  send({ type: "touch", phase: pts.size ? "move" : (e.type === "pointercancel" ? "cancel" : "end"), points: points() });
  if (!pts.size) { tapEnd(); focusByProbe(); }
}
cv.addEventListener("pointerup", pointerUp);
cv.addEventListener("pointercancel", pointerUp);
cv.addEventListener("touchend", focusByProbe);  // iOS はタッチ操作の中でしかキーボードを出せない
cv.addEventListener("wheel", (e) => {
  e.preventDefault(); const p = pos(e);
  send({ type: "wheel", x: p.x, y: p.y, dx: e.deltaX, dy: e.deltaY });
}, { passive: false });
cv.addEventListener("contextmenu", (e) => e.preventDefault());

// 入力欄をタップしたら端末のキーボードを出し、入力欄以外なら閉じる
function showKbd() { kbd.focus({ preventScroll: true }); resetKbd(); }
function focusByProbe() {
  if (MOBILE && !$("sheet").hidden) return;  // カードから送るときは、キーボードで画面を狭めない
  if (probeResult === true || !MOBILE) { if (document.activeElement !== kbd) showKbd(); }
  else if (probeResult === false && document.activeElement === kbd) kbd.blur();
}
kbd.addEventListener("focus", () => $("kbtn").setAttribute("aria-pressed", "true"));
kbd.addEventListener("blur", () => $("kbtn").setAttribute("aria-pressed", "false"));

// ---- 文字入力: テキスト欄の差分を送る(日本語入力は確定時) ----
const SENT = "  ";   // 空の欄では削除キーが届かない端末があるため、番兵の文字を置く
let composing = false;
function resetKbd() { kbd.value = SENT; kbd.setSelectionRange(SENT.length, SENT.length); }
function flush() {
  dropUndo();
  const v = kbd.value;
  if (v.length < SENT.length) {
    for (let i = v.length; i < SENT.length; i++) send({ type: "key", key: "Backspace" });
  } else if (v.startsWith(SENT)) {
    v.slice(SENT.length).split(/(\n)/).forEach((s) => {
      if (s === "\n") send({ type: "key", key: "Enter" }); else if (s) send({ type: "text", text: s });
    });
  } else if (v) {
    send({ type: "text", text: v.replace(/ /g, "") });
  }
  resetKbd();
}
const PASS_KEYS = new Set(["Enter", "Tab", "Escape", "Delete", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"]);
kbd.addEventListener("compositionstart", () => { composing = true; });
kbd.addEventListener("compositionend", () => { composing = false; flush(); });
kbd.addEventListener("input", (e) => { if (!composing && !e.isComposing) flush(); });
kbd.addEventListener("keydown", (e) => {
  if (composing || e.isComposing) return;
  if (PASS_KEYS.has(e.key)) { e.preventDefault(); dropUndo(); send({ type: "key", key: e.key }); }
});

// ---- 操作の帯 ----
$("pill").addEventListener("mousedown", (e) => e.preventDefault());  // 押してもキーボードの出し入れの状態を変えない
$("kbtn").onclick = () => { if (document.activeElement === kbd) kbd.blur(); else showKbd(); };
$("pbtn").onclick = () => { if ($("sheet").hidden) openSheet(); else closeSheet(); };
function fold(on) {
  if (on) closeSheet();
  $("pill").hidden = $("badge").hidden = on; $("unfold").hidden = !on;
}
$("fold").onclick = () => { fold(true); $("unfold").focus({ preventScroll: true }); };
$("unfold").onclick = () => fold(false);
function nav(action) { dropUndo(); ready = false; send({ type: "nav", action }); }
$("back").onclick = () => nav("back");
$("reload").onclick = () => nav("reload");
$("commit").onclick = async () => {
  try {
    $("commit").disabled = true;
    const r = await api("POST", "/login/session/commit");
    told = true;
    await refresh();
    hooks.saved(r);
  } catch (e) { toast(e.message); refresh(); }
};
$("cancel").onclick = async () => {
  try { await api("DELETE", "/login/session"); told = true; await refresh(); hooks.ended(t("中止しました。何も保存していません。")); }
  catch (e) { toast(e.message); refresh(); }
};

// ---- ID とパスワードの貼り付け ----
// 値はこのページのメモリにだけ置き、ログイン操作が終わったら消す
const card = { id: "", pw: "" }, sent = { id: false, pw: false };
const SEND = { id: "ID を送る", pw: "パスワードを送る" }, SENT_MARK = { id: "ID 済み", pw: "パスワード済み" };
const SENT_NOTE = { id: "ID を送りました。", pw: "パスワードを送りました。" };
const clean = (s) => s.replace(/^\s+|\s+$/g, "");
let closing = 0, sending = false;
function closeSheet() {
  clearTimeout(closing); closing = 0;
  $("sheet").hidden = true; $("sheet").textContent = "";
  $("pbtn").setAttribute("aria-expanded", "false"); relayout();
}
function openSheet() {
  hideToast(); $("sheet").hidden = false; $("pbtn").setAttribute("aria-expanded", "true");
  if (card.id || card.pw) cardBar(); else cardForm();
}
function clearCard() { card.id = card.pw = ""; sent.id = sent.pw = false; ready = false; closeSheet(); hideToast(); }

// パスワードマネージャが見分けられるよう、form には ID・パスワード・送信ボタンだけを置く
function cardForm() {
  clearTimeout(closing);
  $("sheet").innerHTML = `<form id="login"><label for="c1">${t("ID・メールアドレス")}</label><input id="c1" name="username" type="text" autocomplete="username" autocapitalize="none" spellcheck="false">`
    + `<label for="c2">${t("パスワード")}</label><input id="c2" name="password" type="password" autocomplete="current-password">`
    + `<button id="ok" class="go big" type="submit">${t("入力完了・サイトへ送る")}</button></form>`;
  const a = $("c1"), b = $("c2"), ok = $("ok"); let auto = 0;
  a.value = card.id; b.value = card.pw;
  const update = (e) => {
    const id = clean(a.value), pw = clean(b.value), changed = id !== card.id || pw !== card.pw;
    if (id !== card.id) sent.id = false;
    if (pw !== card.pw) sent.pw = false;
    card.id = id; card.pw = pw; ok.disabled = !id && !pw;
    if (!e || !changed) return;
    clearTimeout(auto);
    // 貼り付けか自動入力で 2 つそろったら、ボタンを押さなくても進む(手入力の途中では進まない)
    if (id && pw && !/^(insertText|insertComposition|delete)/.test(e.inputType || "")) auto = setTimeout(() => { if (a.isConnected) cardBar(); }, 600);
  };
  for (const x of [a, b]) { x.addEventListener("input", update); x.addEventListener("change", update); }
  update();
  $("login").addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
  $("login").addEventListener("submit", (e) => { e.preventDefault(); clearTimeout(auto); update(); if (!ok.disabled) cardBar(); });
  a.focus({ preventScroll: true });
}
function cardBar() {
  const button = (k) => `<button data-s="${k}" class="${sent[k] ? "done" : "go"}" style="flex:${k === "pw" ? 1.4 : 1}" ${card[k] ? "" : "disabled"}>`
    + (sent[k] ? icon("ok", 18) + t(SENT_MARK[k]) : t(SEND[k])) + "</button>";
  $("sheet").innerHTML = `<div id="bar">${button("id")}${button("pw")}<button id="edit">${t("編集")}</button></div>`;
  for (const b of $("sheet").querySelectorAll("[data-s]")) b.onclick = () => sendCard(b.dataset.s);
  $("edit").onclick = cardForm;
  relayout();
}
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
async function sendCard(k) {
  if (sending) return;
  sending = true;
  try {
    // 入力欄を押した直後は、押した場所の応答が届くまで少し待つ
    for (let i = 0; ready === null && i < 20; i++) await pause(50);
    if (!card[k] || $("sheet").hidden) return;
    if (ready !== true) { toast(t(sent.id || sent.pw ? "次に送る入力欄を、サイトの画面で押してください。" : "先に、サイトの入力欄を押してください。")); return; }
    if (!send({ type: "text", text: card[k] })) { toast(t("サーバにつながっていません。少し待ってから、もう一度押してください。")); return; }
    const before = { ...sent }, length = [...card[k]].length;
    sent[k] = true; ready = false; clearTimeout(closing);
    cardBar();
    const all = ["id", "pw"].every((x) => !card[x] || sent[x]);
    toast(t(all && card.id && card.pw ? "ID とパスワードを送りました。" : SENT_NOTE[k]), () => undo(length, before));
    if (all) closing = setTimeout(() => { closeSheet(); sent.id = sent.pw = false; }, 1200);
  } finally { sending = false; }
}
// 送った文字数ぶんの削除キーで戻す(サイトの入力欄を直接書き換えると、サイトが気づかないことがある)
function undo(length, before) {
  for (let i = 0; i < length; i++) send({ type: "key", key: "Backspace" });
  clearTimeout(closing); Object.assign(sent, before); ready = true;
  if ($("pill").hidden) return;
  $("sheet").hidden = false; $("pbtn").setAttribute("aria-expanded", "true"); cardBar();
}

// ---- 状態の反映 ----
let told = false;  // 終わったことを、中止・保存の側で知らせたか
function render(s) {
  const running = s.state === "running" || s.state === "committing", was = !$("run").hidden;
  $("run").hidden = !running;
  document.body.classList.toggle("running", running);
  $("commit").disabled = $("cancel").disabled = s.state !== "running";
  if (running) {
    $("site").textContent = hooks.label(s.profile || "");
    $("remain").textContent = Math.floor(s.remaining / 60) + ":" + String(s.remaining % 60).padStart(2, "0");
    if (!was) { told = false; hooks.running(true); fold(false); $("host").textContent = ""; }
    if (!ws) connect();
    if (!was) relayout();
  } else {
    if (ws) { ws.close(); ws = null; }
    if (was) {
      clearCard(); kbd.blur(); vw = vh = 0; ctx.clearRect(0, 0, cv.width, cv.height);
      hooks.running(false);
      if (state === "running" && !told) hooks.ended(t("ログイン操作が終了しました（時間切れ、または別の端末での取り消し）。何も保存していません。"));
    }
  }
  state = s.state;
}
async function refresh() {
  try { render(await api("GET", "/login/session")); }
  catch (e) { if (!$("run").hidden) toast(e.message); }  // 開いていないときの失敗は、開くときに示す
}

/** サーバ上のブラウザを開く。失敗したら例外を投げる。 */
export async function start(profile, startUrl) {
  render(await api("POST", "/login/session", { profile, start_url: startUrl || undefined, mobile: MOBILE }));
}
/** 別の端末で始めた操作や、読み込み直す前の操作も表示する。 */
export async function init(h) {
  hooks = { ...hooks, ...h };
  await refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 2000);
}
