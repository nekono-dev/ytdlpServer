// ログインのお試しで映す、架空のサイト。本物ではサーバ上のブラウザが返す映像を、このページの中で描き、送られた操作を受け取る
(() => {
const L = (ja, en) => (document.documentElement.lang === "en" ? en : ja);
const HOST = "https://video.example.com", F = 'system-ui,"Hiragino Sans","Noto Sans JP",sans-serif';
const fresh = () => ({ page: "login", id: "", pw: "", focus: "", error: false, scroll: 0 });
let s = fresh(), ws = null, w = 390, h = 600, dpr = 2, dirty = false, busy = false, speed = 0, touch = null;
const cv = document.createElement("canvas"), c = cv.getContext("2d");
// 置き場所。幅の広い画面では、中央の 440px に置く
const col = () => { const cw = Math.min(w, 440); return { x: (w - cw) / 2 + 22, w: cw - 44 }; };
const Y = { id: 520, pw: 612, go: 692 }, length = () => (s.page === "login" ? 1130 : 900);
const rect = (k) => ({ ...col(), y: Y[k], h: 50 });
const hit = (x, y) => s.page === "login" && y > 56 ? ["id", "pw", "go"].find((k) => { const r = rect(k); return x >= r.x && x <= r.x + r.w && y + s.scroll >= r.y && y + s.scroll <= r.y + r.h; }) : undefined;
const limit = () => { s.scroll = Math.max(0, Math.min(s.scroll, Math.max(0, length() - h))); };
// 下に浮かぶ操作の帯や知らせに隠れていないか
const visible = (k) => { const y = Y[k] - s.scroll; return y > 64 && y + 50 < document.getElementById("dock").getBoundingClientRect().top - document.getElementById("cv").getBoundingClientRect().top; };
/** 押した欄を、操作の帯や知らせに隠れない高さへ寄せる。 */
function bring(k) { const to = Math.max(0, Math.min(Y[k] - 120, length() - h)); speed = 0; const move = () => { if (touch || s.focus !== k) return; const d = to - s.scroll; s.scroll = Math.abs(d) < 1 ? to : s.scroll + d * 0.25; paint(); if (s.scroll !== to) requestAnimationFrame(move); }; move(); }
function next() { return s.page !== "login" ? "" : !s.id ? "id" : !s.pw ? "pw" : "go"; }

function draw() {
  cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); c.setTransform(dpr, 0, 0, dpr, 0, 0);
  const { x, w: cw } = col(), box = (bx, by, bw, bh, r, fill, line, lw = 1) => { c.beginPath(); c.roundRect(bx, by, bw, bh, r); if (fill) { c.fillStyle = fill; c.fill(); } if (line) { c.strokeStyle = line; c.lineWidth = lw; c.stroke(); } };
  const say = (v, tx, ty, size = 15, weight = 400, color = "#222", align = "left") => { c.font = `${weight} ${size}px ${F}`; c.fillStyle = color; c.textAlign = align; c.textBaseline = "middle"; c.fillText(v, tx, ty, align === "left" ? x + cw - tx - (tx > x ? 8 : 0) : cw); };
  c.fillStyle = "#fff"; c.fillRect(0, 0, w, h); c.save(); c.translate(0, -s.scroll);
  const art = (bx, by, bw, bh, i) => { c.save(); box(bx, by, bw, bh, 10, ["#2b5876", "#8a4f7d", "#3c6e5a", "#9a5b34"][i % 4]); c.clip(); c.fillStyle = "#ffffff38"; c.beginPath(); c.moveTo(bx, by + bh); c.lineTo(bx + bw * .35, by + bh * .4); c.lineTo(bx + bw * .6, by + bh * .75); c.lineTo(bx + bw * .8, by + bh * .5); c.lineTo(bx + bw, by + bh); c.fill(); c.fillStyle = "#ffd27a"; c.beginPath(); c.arc(bx + bw * .8, by + bh * .25, bh * .1, 0, 7); c.fill(); c.restore(); };
  if (s.page === "login") {
    art(x, 76, cw, 170, 0); say(L("会員限定ライブ 配信中", "Members-only live, on now"), x, 274, 19, 700);
    say(L("この動画を見るには、ログインが必要です。", "You need to log in to watch this video."), x, 304, 14, 400, "#555");
    box(x, 330, cw, 84, 10, "#eef3f8"); say(L("お試し用の架空のサイトです", "This site is made up for the demo"), x + 14, 356, 14, 700, "#1f4e79"); say(L("本物のIDやパスワードは入れないでください", "Do not enter a real ID or password"), x + 14, 384, 14, 400, "#1f4e79");
    say(L("ログイン", "Log in"), x, 454, 22, 700);
    for (const [k, label, v] of [["id", L("メールアドレス", "Email"), s.id], ["pw", L("パスワード", "Password"), "•".repeat([...s.pw].length)]]) {
      say(label, x, Y[k] - 16, 14, 600); box(x, Y[k], cw, 50, 8, "#fff", s.focus === k ? "#2f7fd0" : "#8a94a0", s.focus === k ? 3 : 1); say(v, x + 14, Y[k] + 26, 17);
      if (s.focus === k) { c.font = `400 17px ${F}`; const tw = Math.min(c.measureText(v).width, cw - 30); c.fillStyle = "#2f7fd0"; c.fillRect(x + 16 + tw, Y[k] + 13, 2, 24); }
    }
    box(x, Y.go, cw, 50, 8, "#1f4e79"); say(L("ログイン", "Log in"), x + cw / 2, Y.go + 26, 16, 700, "#fff", "center");
    if (s.error) say(L("メールアドレスとパスワードを入れてください。", "Enter your email and password."), x, Y.go + 72, 14, 600, "#b3261e");
    const k = next(), ring = document.getElementById("sheet").textContent || k === "go"; if (ring && s.focus !== k) { c.setLineDash([7, 5]); box(x - 6, Y[k] - 6, cw + 12, 62, 12, null, "#2f7fd0", 3); c.setLineDash([]); }
    say("SAMPLE TV", x, 800, 13, 400, "#888");
  } else {
    say(L("ログインしました", "You are logged in"), x, 92, 22, 700); say("demo@example.com", x, 122, 14, 400, "#555");
    for (let i = 0; i < 6; i++) { const bw = (cw - 14) / 2, bx = x + (i % 2) * (bw + 14), by = 152 + Math.floor(i / 2) * 148; art(bx, by, bw, 100, i); say(L("会員限定 ", "Members ") + (i + 1), bx, by + 118, 14, 600); }
  }
  c.restore(); c.fillStyle = "#1f4e79"; c.fillRect(0, 0, w, 56); box(x, 15, 26, 26, 8, "#ffd27a"); say("SAMPLE TV", x + 36, 29, 17, 800, "#fff");
}
function paint() { dirty = true; if (busy || !ws) return; busy = true; dirty = false; draw(); cv.toBlob((b) => { ws?.onmessage?.({ data: b }); requestAnimationFrame(() => { busy = false; if (dirty) paint(); }); }, "image/jpeg", 0.9); }
const tell = (o) => ws?.onmessage?.({ data: JSON.stringify(o) });
const go = (page) => { s.page = page; s.focus = ""; s.scroll = 0; speed = 0; tell({ type: "url", url: HOST + (page === "login" ? "/login" : "/home") }); paint(); };
function press(k) { s.focus = k === "go" ? "" : k ?? ""; if (k === "go") { s.error = !s.id || !s.pw; if (!s.error) return go("home"); } paint(); if (s.focus) bring(k); }
function glide() { if (Math.abs(speed) < 0.3 || touch) return; s.scroll += speed; speed *= 0.95; limit(); paint(); requestAnimationFrame(glide); }
const IN = {
  viewport(m) { w = m.width; h = m.height; dpr = m.dpr || 1; if (s.focus && !visible(s.focus)) s.scroll = Y[s.focus] - h * 0.3; limit(); paint(); },
  probe(m) { const k = hit(m.x, m.y); setTimeout(() => tell({ type: "probe", seq: m.seq, editable: k === "id" || k === "pw" }), 0); },
  touch(m) {
    const p = m.points[0];
    if (m.phase === "start") { touch = { x: p.x, y: p.y, last: p.y, at: performance.now(), moved: false }; speed = 0; }
    else if (m.phase === "move" && touch && p) { if (Math.abs(p.y - touch.y) > 8) touch.moved = true; if (touch.moved) { const now = performance.now(); speed = (touch.last - p.y) / Math.max(1, (now - touch.at) / 16); s.scroll += touch.last - p.y; touch.at = now; limit(); paint(); } touch.last = p.y; }
    else if (touch) { const t = touch; touch = null; if (m.phase === "end" && !t.moved) press(hit(t.x, t.y)); else if (performance.now() - t.at < 80) glide(); }
  },
  mouse(m) { if (m.phase === "up") press(hit(m.x, m.y)); },
  wheel(m) { s.scroll += m.dy; limit(); paint(); },
  text(m) { if (s.focus) { s[s.focus] += m.text; s.error = false; paint(); } },
  key(m) { if (m.key === "Backspace" && s.focus) s[s.focus] = [...s[s.focus]].slice(0, -1).join(""); else if (m.key === "Tab") s.focus = s.focus === "id" ? "pw" : "id"; else if (m.key === "Enter" && s.focus) return press("go"); paint(); },
  nav(m) { if (m.action === "back") go("login"); else { s.id = s.page === "login" ? "" : s.id; s.pw = ""; s.error = false; go(s.page); } },
};
window.demoSite = { HOST, reset: () => { s = fresh(); }, paint, logged: () => s.page === "home", next, focus: () => s.focus, visible, place: (k) => Y[k] - s.scroll + 25 };
const Real = window.WebSocket;
window.WebSocket = class {
  constructor(url) { if (!String(url).endsWith("/login/ws")) throw new Error("お試しでは使えません"); this.readyState = 0; ws = this; busy = false; setTimeout(() => { if (ws !== this) return; this.readyState = 1; this.onopen?.(); tell({ type: "url", url: HOST + "/login" }); }, 300); }
  send(text) { const m = JSON.parse(text); IN[m.type]?.(m); }
  close() { this.readyState = 3; if (ws === this) ws = null; this.onclose?.(); }
};
})();
