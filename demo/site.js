// ログインのお試しで映す、架空のサイト。本物ではサーバ上のブラウザの映像が届くところを、このページの中で描き、
// 操作画面 (login.js) が送る操作に答える。やり取りの形は services/browser の /login/ws と同じ。
(() => {
const ORIGIN = "https://video.example.com";  // example.com は説明用のドメインで、実在のサイトにはならない
const FONT = 'system-ui,"Hiragino Sans","Noto Sans JP",sans-serif';
const HEAD = 56, FIELD = 50;                     // 上の帯と、入力欄の高さ
const TOP = { id: 520, pw: 612, go: 692 };       // 入力欄とボタンの、ページの上からの位置
const BLUE = "#2f7fd0", NAVY = "#1f4e79", GREY = "#555";
const L = (ja, en) => (document.documentElement.lang === "en" ? en : ja);
const $ = (id) => document.getElementById(id);

const first = () => ({ page: "login", id: "", pw: "", focus: "", error: false, scroll: 0 });
let site = first(), socket = null, touch = null, speed = 0;
let width = 390, height = 600, dpr = 2;
const canvas = document.createElement("canvas"), ctx = canvas.getContext("2d");

// ---- 配置 ----
/** 中身の左端と幅。広い画面では、中央の 440px に置く。 */
const column = () => { const w = Math.min(width, 440); return { x: (width - w) / 2 + 22, w: w - 44 }; };
const pageHeight = () => (site.page === "login" ? 1130 : 900);
const clampScroll = (y) => Math.max(0, Math.min(y, pageHeight() - height));
/** 押した場所にある欄: id・pw・go(ログインのボタン)。無ければ空。 */
function fieldAt(x, y) {
  const c = column();
  if (site.page !== "login" || y < HEAD || x < c.x || x > c.x + c.w) return "";
  return Object.keys(TOP).find((k) => y + site.scroll >= TOP[k] && y + site.scroll <= TOP[k] + FIELD) ?? "";
}
/** 次に操作する欄。ログインした後は空。 */
const next = () => (site.page !== "login" ? "" : !site.id ? "id" : !site.pw ? "pw" : "go");
/** 欄が、画面の外や、下に浮かぶ操作の帯・知らせに隠れていないか。 */
function visible(field) {
  const y = TOP[field] - site.scroll, bottom = $("dock").getBoundingClientRect().top - $("cv").getBoundingClientRect().top;
  return y > HEAD && y + FIELD < bottom;
}

// ---- 描画 ----
function box(x, y, w, h, radius, fill, line, lineWidth = 1) {
  ctx.beginPath(); ctx.roundRect(x, y, w, h, radius);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (line) { ctx.strokeStyle = line; ctx.lineWidth = lineWidth; ctx.stroke(); }
}
function text(value, x, y, { size = 14, weight = 400, color = "#222", align = "left", max } = {}) {
  ctx.font = `${weight} ${size}px ${FONT}`; ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = "middle";
  ctx.fillText(value, x, y, max);
}
function picture(x, y, w, h, ground) {
  ctx.save();
  box(x, y, w, h, 10, ground); ctx.clip();
  ctx.fillStyle = "#ffffff38"; ctx.beginPath(); ctx.moveTo(x, y + h);
  for (const [px, py] of [[.35, .4], [.6, .75], [.8, .5], [1, 1]]) ctx.lineTo(x + w * px, y + h * py);
  ctx.fill();
  ctx.fillStyle = "#ffd27a"; ctx.beginPath(); ctx.arc(x + w * .8, y + h * .25, h * .1, 0, 7); ctx.fill();
  ctx.restore();
}
function drawLogin({ x, w }) {
  picture(x, 76, w, 170, "#2b5876");
  text(L("会員限定ライブ 配信中", "Members-only live, on now"), x, 274, { size: 19, weight: 700, max: w });
  text(L("この動画を見るには、ログインが必要です。", "You need to log in to watch this video."), x, 304, { color: GREY, max: w });
  box(x, 330, w, 84, 10, "#eef3f8");
  text(L("お試し用の架空のサイトです", "This site is made up for the demo"), x + 14, 356, { weight: 700, color: NAVY, max: w - 28 });
  text(L("本物のIDやパスワードは入れないでください", "Do not enter a real ID or password"), x + 14, 384, { color: NAVY, max: w - 28 });
  text(L("ログイン", "Log in"), x, 454, { size: 22, weight: 700 });
  for (const [k, label, value] of [["id", L("メールアドレス", "Email"), site.id], ["pw", L("パスワード", "Password"), "•".repeat([...site.pw].length)]]) {
    const y = TOP[k], on = site.focus === k;
    text(label, x, y - 16, { weight: 600 });
    box(x, y, w, FIELD, 8, "#fff", on ? BLUE : "#8a94a0", on ? 3 : 1);
    text(value, x + 14, y + 26, { size: 17, max: w - 28 });
    if (on) { ctx.fillStyle = BLUE; ctx.fillRect(x + 16 + Math.min(ctx.measureText(value).width, w - 30), y + 13, 2, 24); }
  }
  box(x, TOP.go, w, FIELD, 8, NAVY);
  text(L("ログイン", "Log in"), x + w / 2, TOP.go + 26, { size: 16, weight: 700, color: "#fff", align: "center" });
  if (site.error) text(L("メールアドレスとパスワードを入れてください。", "Enter your email and password."), x, TOP.go + 72, { weight: 600, color: "#b3261e", max: w });
  // 次に押す欄の印
  const mark = next();
  if (mark !== site.focus && (mark === "go" || !$("sheet").hidden)) {
    ctx.setLineDash([7, 5]); box(x - 6, TOP[mark] - 6, w + 12, FIELD + 12, 12, null, BLUE, 3); ctx.setLineDash([]);
  }
}
function drawHome({ x, w }) {
  text(L("ログインしました", "You are logged in"), x, 92, { size: 22, weight: 700 });
  text(site.id, x, 122, { color: GREY, max: w });
  const cell = (w - 14) / 2;
  ["#2b5876", "#8a4f7d", "#3c6e5a", "#9a5b34", "#2b5876", "#8a4f7d"].forEach((ground, i) => {
    const cx = x + (i % 2) * (cell + 14), cy = 152 + Math.floor(i / 2) * 148;
    picture(cx, cy, cell, 100, ground);
    text(L("会員限定 {0}", "Members {0}").replace("{0}", i + 1), cx, cy + 118, { weight: 600 });
  });
}
function draw() {
  const c = column();
  canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, width, height);
  ctx.save(); ctx.translate(0, -site.scroll);
  (site.page === "login" ? drawLogin : drawHome)(c);
  ctx.restore();
  ctx.fillStyle = NAVY; ctx.fillRect(0, 0, width, HEAD);
  box(c.x, 15, 26, 26, 8, "#ffd27a");
  text("SAMPLE TV", c.x + 36, 29, { size: 17, weight: 800, color: "#fff" });
}
let drawing = false, stale = false;
/** 描いて、画像として送る。前の画像を作っている間に頼まれた分は、まとめて 1 回にする。 */
function paint() {
  stale = true;
  if (drawing || socket?.readyState !== 1) return;  // つながって画面の大きさが届くまでは描かない
  drawing = true; stale = false;
  const to = socket;
  draw();
  canvas.toBlob((blob) => {
    if (to === socket) to.onmessage?.({ data: blob });
    requestAnimationFrame(() => { drawing = false; if (stale) paint(); });
  }, "image/jpeg", 0.9);
}

// ---- 操作 ----
const tell = (message) => socket?.onmessage?.({ data: JSON.stringify(message) });
function open(page) {
  Object.assign(site, { page, focus: "", error: false, scroll: 0 }); speed = 0;
  tell({ type: "url", url: ORIGIN + (page === "login" ? "/login" : "/home") });
  paint();
}
function press(field) {
  site.focus = field === "go" ? "" : field;
  if (field === "go") {
    site.error = !site.id || !site.pw;
    if (!site.error) { open("home"); return; }
  }
  paint();
  if (site.focus) bring(site.focus);
}
/** 押した欄を、操作の帯や知らせに隠れない高さへ寄せる。 */
function bring(field) {
  const to = clampScroll(TOP[field] - 120);
  speed = 0;
  const step = () => {
    if (touch || site.focus !== field) return;
    const rest = to - site.scroll;
    site.scroll = Math.abs(rest) < 1 ? to : site.scroll + rest * 0.25;
    paint();
    if (site.scroll !== to) requestAnimationFrame(step);
  };
  step();
}
const scrollBy = (dy) => { site.scroll = clampScroll(site.scroll + dy); paint(); };
/** 指を離した後の、惰性のスクロール。 */
function glide() {
  if (touch || Math.abs(speed) < 0.3) return;
  scrollBy(speed); speed *= 0.95;
  requestAnimationFrame(glide);
}
const INPUT = {
  viewport(m) {
    ({ width, height, dpr = 1 } = m);
    // キーボードで画面が縮んだら、入力中の欄を見える位置に置く
    if (site.focus && !visible(site.focus)) site.scroll = TOP[site.focus] - 120;
    scrollBy(0);
  },
  probe(m) {
    const field = fieldAt(m.x, m.y);
    setTimeout(() => tell({ type: "probe", seq: m.seq, editable: field === "id" || field === "pw" }));
  },
  touch({ phase, points: [p] }) {
    const at = performance.now();
    if (phase === "start") { touch = { x: p.x, y: p.y, last: p.y, at, moved: false }; speed = 0; return; }
    if (!touch) return;
    if (phase === "move") {
      if (!p) return;
      touch.moved ||= Math.abs(p.y - touch.y) > 8;
      if (touch.moved) { speed = (touch.last - p.y) / Math.max(1, (at - touch.at) / 16); scrollBy(touch.last - p.y); }
      Object.assign(touch, { last: p.y, at });
      return;
    }
    const ended = touch;
    touch = null;
    if (phase === "end" && !ended.moved) press(fieldAt(ended.x, ended.y));
    else if (at - ended.at < 80) glide();
  },
  mouse({ phase, x, y }) { if (phase === "up") press(fieldAt(x, y)); },
  wheel({ dy }) { scrollBy(dy); },
  text({ text: value }) { if (site.focus) { site[site.focus] += value; site.error = false; paint(); } },
  key({ key }) {
    if (!site.focus) return;
    if (key === "Enter") press("go");
    else if (key === "Tab") press(site.focus === "id" ? "pw" : "id");
    else if (key === "Backspace") { site[site.focus] = [...site[site.focus]].slice(0, -1).join(""); paint(); }
  },
  nav({ action }) {
    if (site.page === "login" && action === "reload") site.id = site.pw = "";
    open(action === "back" ? "login" : site.page);
  },
};

/** login.js がつなぐ先。本物の WebSocket の代わりに、上の架空のサイトへつなぐ。 */
window.WebSocket = class {
  readyState = 0;
  constructor() {
    socket = this;
    setTimeout(() => {
      if (socket !== this) return;
      this.readyState = 1;
      this.onopen?.();
      tell({ type: "url", url: ORIGIN + "/login" });
    }, 300);
  }
  send(data) { const m = JSON.parse(data); INPUT[m.type]?.(m); }
  close() { this.readyState = 3; if (socket === this) socket = null; this.onclose?.(); }
};
window.demoSite = {
  ORIGIN, next, visible, paint,
  reset: () => { site = first(); touch = null; speed = 0; },
  loggedIn: () => site.page === "home",
  focused: () => site.focus,
  /** 欄の中央の、画面の上からの位置。テストで押すときに使う。 */
  placeOf: (field) => TOP[field] - site.scroll + FIELD / 2,
};
})();
