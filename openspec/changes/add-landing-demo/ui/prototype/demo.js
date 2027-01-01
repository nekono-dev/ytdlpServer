// お試しページの模擬サーバ。本物の操作画面 (services/web/src) の通信を、このページの中だけで受け答えする。外へは何も送らない
(() => {
const realFetch = window.fetch.bind(window), now = () => Date.now() / 1000, ja = () => document.documentElement.lang !== "en";
const INITIAL = { options: "--format bv*+ba/best --merge-output-format mp4", savedir: "", namefield: "%(title)s [%(id)s]" };
const pic = (a, b, shape) => "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><rect width="320" height="180" fill="${a}"/>${shape.replaceAll("$", b)}</svg>`);
const PICS = [pic("#8fb4d6", "#fff", '<path d="M0 130 80 50l60 60 60-76 120 100v46H0z" fill="$"/>'), pic("#5b3a29", "#ff9d3b", '<path d="M130 150q-20-50 30-110 50 60 30 110z" fill="$"/>'), pic("#2f5d50", "#ffd27a", '<circle cx="220" cy="60" r="28" fill="$"/><path d="M0 180 120 80l90 100z" fill="#1d3b33"/>')];
const TITLES = [["雪の日の山小屋", "Snowy cabin day"], ["薪ストーブの朝食", "Wood stove breakfast"], ["月夜のキャンプ", "Camping under the moon"]];
const url = (n) => `https://www.youtube.com/watch?v=sample-${n}`;
const MEMBERS = demoSite.HOST + "/watch/members-only", MEMBER_TITLE = ["会員限定ライブ", "Members-only live"];
let seq = 1, session = null, sites = [], relogin = [], history = [], later = [], notifying = false, base = { ...INITIAL };
const hostOf = (u) => { try { return new URL(u).hostname; } catch { return ""; } };
const jobs = [{ id: "s0", url: url(0), pic: 1, title: TITLES[1], savedir: "youtube", created_at: now() - 900, done: now() - 840 }];
// 経過した秒数から、ジョブの今の様子を決める: 解析 → 待機 → 映像 → 音声 → 結合 → 完了
function view(j) {
  const e = now() - j.created_at, out = { id: j.id, url: j.url, savedir: j.savedir, created_at: j.created_at, finished_at: null, failed_count: 0, error: "", error_code: "", auth_profile: "", title: "", thumbnail: "" };
  if (!j.done && e < 2) return { ...out, status: "probing" };
  if (!j.done && hostOf(j.url) === "video.example.com" && sites.find((x) => x.name === "sample")?.login !== "valid") return { ...out, status: "failed", finished_at: j.created_at + 2, failed_count: 1, error: "", error_code: "login_required", auth_profile: "sample" };
  Object.assign(out, { title: j.title[ja() ? 0 : 1], thumbnail: PICS[j.pic] });
  if (j.done) return { ...out, status: "completed", finished_at: j.done };
  if (e < 4) return { ...out, status: "queued" };
  const run = (stage, from, len, size) => { const r = (e - from) / len; return { ...out, status: "in_progress", progress: { stage, percent: r * 100, speed: size / len, eta: Math.ceil(len * (1 - r)), downloaded: size * r } }; };
  if (e < 16) return run("video", 4, 12, 180e6);
  if (e < 19) return run("audio", 16, 3, 12e6);
  if (e < 21) return { ...out, status: "in_progress", progress: { stage: "merge", percent: null } };
  j.done = j.created_at + 21;
  if (notifying) history.unshift({ kind: "completed", title: out.title, at: j.done, pair: j.title });
  return view(j);
}
const add = (body) => { const n = seq++, member = hostOf(body.url) === "video.example.com", k = member ? 2 : (n - 1) % 2, j = { id: "s" + n, url: body.url, pic: k, title: member ? MEMBER_TITLE : TITLES[k], savedir: body.savedir || "", created_at: now() }; jobs.unshift(j); return j; };
const fill = (s) => ({ ...s, ...Object.fromEntries(Object.entries(INITIAL).map(([k, v]) => [k, s[k] || v])), module: s.module || s.standard_module || null });
const unpack = (b) => { const { module, ...rest } = b; return { ...rest, module: module ? JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(module), (c) => c.charCodeAt(0)))) : null }; };
const ready = (async () => {
  const [{ presets }, mods] = await Promise.all(["presets.json", "site_modules.json"].map((f) => realFetch(f).then((r) => r.json())));
  const standard = mods.modules ?? mods;
  sites = presets.map((p) => ({ ...p, ...INITIAL, preset: true, login: p.name === "niconico" ? "valid" : "missing", updated_at: null, standard_module: standard[p.name] ?? null, savedir: p.name }));
  sites.unshift({ name: "sample", label: "SAMPLE TV", domains: ["video.example.com"], start_url: demoSite.HOST + "/login", preset: true, login: "missing", updated_at: null, standard_module: null, ...INITIAL, savedir: "sample" });
  relogin = [{ name: "niconico", label: "ニコニコ", enabled: false, days_before: 3, time: "09:00" }];
})();
const status = () => (session ? { state: "running", profile: session.profile, remaining: Math.max(0, Math.round(session.until - now())) } : { state: "idle" });
const ROUTES = [
  ["GET", /^\/settings$/, () => ({ initial: INITIAL, default: fill(base), sites: sites.map(fill) })],
  ["PUT", /^\/settings\/default$/, (b) => { base = unpack(b); return {}; }],
  ["PUT", /^\/settings\/sites\/(.+)$/, (b, n) => { let s = sites.find((x) => x.name === n); if (!s) sites.push(s = { name: n, label: n, preset: false, login: "missing", start_url: null, standard_module: null }); Object.assign(s, unpack(b)); return {}; }],
  ["DELETE", /^\/settings\/sites\/(.+)$/, (b, n) => { sites = sites.filter((s) => s.name !== n); return {}; }],
  ["DELETE", /^\/login\/profiles\//, () => ({})],
  ["GET", /^\/jobs$/, () => { const list = jobs.map(view), counts = {}; for (const j of list) counts[j.status] = (counts[j.status] || 0) + 1; return { jobs: list, counts, ttl: 30 * 86400 }; }],
  ["DELETE", /^\/jobs$/, () => { const n = jobs.length; for (let i = n - 1; i >= 0; i--) if (jobs[i].done) jobs.splice(i, 1); return { count: n - jobs.length }; }],
  ["DELETE", /^\/jobs\/(.+)$/, (b, id) => { const i = jobs.findIndex((j) => j.id === id); if (i >= 0) jobs.splice(i, 1); return {}; }],
  ["POST", /^\/download$/, (b) => ({ id: add(b).id })],
  ["POST", /^\/download\/retry$/, (b) => { for (const j of jobs) if (b.ids.includes(j.id)) { j.done = 0; j.created_at = now() - 2; } return { count: b.ids.length }; }],
  ["GET", /^\/schedule$/, () => later],
  ["POST", /^\/schedule$/, (b) => { later.push(b); return {}; }],
  ["POST", /^\/download\/scheduled$/, (b) => { const list = later.splice(0, b.count === "all" ? later.length : b.count); list.forEach(add); return { count: list.length }; }],
  ["GET", /^\/push\/key$/, () => ({ key: "AAEC" })],
  ["GET", /^\/push\/history$/, () => ({ items: history.map((h) => ({ ...h, title: h.pair[ja() ? 0 : 1] })) })],
  ["GET", /^\/push\/relogin-settings$/, () => ({ sites: relogin })],
  ["PUT", /^\/push\/relogin-settings\/(.+)$/, (b, n) => Object.assign(relogin.find((s) => s.name === n), b)],
  ["POST", /^\/push\/subscriptions$/, () => { notifying = true; return {}; }],
  ["DELETE", /^\/push\/subscriptions$/, () => { notifying = false; return {}; }],
  ["GET", /^\/login\/session$/, () => status()],
  ["POST", /^\/login\/session$/, (b) => { demoSite.reset(); session = { profile: b.profile, until: now() + 3600 }; return status(); }],
  ["DELETE", /^\/login\/session$/, () => { session = null; return {}; }],
  ["POST", /^\/login\/session\/commit$/, () => {
    if (!demoSite.logged()) return [409, ja() ? "まだログインしていません。サイトの「ログイン」を押してから保存してください。" : "Not logged in yet. Press “Log in” on the site, then save."];
    const { profile } = session, site = sites.find((x) => x.name === profile); session = null; Object.assign(site, { login: "valid", updated_at: now() });
    return { profile, saved: 12 };
  }],
];
window.fetch = async (path, o = {}) => {
  await ready;
  const method = o.method || "GET", p = new URL(path, location).pathname;
  for (const [m, re, work] of ROUTES) { const hit = m === method && String(path).startsWith("/") && p.match(re); if (hit) {
    const r = work(o.body ? JSON.parse(o.body) : {}, hit[1] && decodeURIComponent(hit[1]));
    return Array.isArray(r) && typeof r[0] === "number" ? Response.json({ message: r[1] }, { status: r[0] }) : Response.json(r);
  } }
  return Response.json({ message: "お試しでは使えません。" }, { status: 501 });
};
// 通知: 端末の許可は求めず、登録も送信もしない
const sub = { endpoint: "demo", options: { applicationServerKey: new Uint8Array([0, 1, 2]) }, toJSON: () => ({ endpoint: "demo" }), unsubscribe: async () => { current = null; } };
let current = null;
const pushManager = { getSubscription: async () => current, subscribe: async () => (current = sub) };
const put = (o, k, value) => Object.defineProperty(o, k, { value, configurable: true });
put(window, "PushManager", class {});
put(window, "Notification", { permission: "default", requestPermission: async () => (window.Notification.permission = "granted") });
put(navigator, "serviceWorker", { register: async () => ({ pushManager }), ready: Promise.resolve({ pushManager }), getRegistration: async () => ({ pushManager }), addEventListener() {}, startMessages() {} });
const media = window.matchMedia.bind(window);
window.matchMedia = (q) => (q === "(display-mode: standalone)" ? { matches: true } : media(q));
// 帯: お試しであることと、次にすることを示す
const T = (a, b) => (ja() ? a : b), at = (id) => document.getElementById(id);
const DUMMY = ["demo@example.com", "demo-password"];
function put2(value) { const tab = document.querySelector("#nav [data-v=add]"); if (!at("url")) tab?.click(); const u = at("url"); if (!u) return; u.value = value; u.dispatchEvent(new Event("input", { bubbles: true })); }
const DO = { video: () => put2(url(seq)), member: () => put2(MEMBERS), dummy: () => { ["c1", "c2"].forEach((id, i) => { const e = at(id); if (e) { e.value = DUMMY[i]; e.dispatchEvent(new Event("input", { bubbles: true })); } }); } };
/** 今の画面で次にすること: [文, 押すところ, 帯に出すボタン]。 */
function guide() {
  if (!at("run").hidden) {
    if (demoSite.logged()) return [T("ログインできました。「保存」を押してください", "Logged in. Now press “Save”"), at("commit")];
    const k = demoSite.next(), bar = at("bar"), field = k === "id" ? T("メールアドレス", "Email") : T("パスワード", "Password");
    if (k === "go") return [demoSite.visible(k) ? T("サイトの「ログイン」を押してください", "Press “Log in” on the site") : T("画面を上へ動かし、サイトの「ログイン」を押してください", "Scroll the site, then press its “Log in”")];
    if (at("login")) return [T("本物は入れず、ダミーの値を使ってください", "Use dummy values (never real ones)"), null, [["dummy", T("ダミーを入れる", "Fill in")]]];
    if (!bar) return [T("貼り付けのボタンを押し、IDとパスワードの欄を開きます", "Press the paste button to open the ID and password card"), at("pbtn")];
    if (demoSite.focus() === k) { const b = bar.querySelector(`[data-s=${k}]`); return [T(`「${b.textContent}」を押してください`, `Press “${b.textContent}”`), b]; }
    return [demoSite.visible(k) ? T(`サイトの「${field}」の欄を押してください`, `Touch the “${field}” field on the site`) : T(`画面を上へ動かし、「${field}」の欄を押してください`, `Scroll the site and touch the “${field}” field`)];
  }
  const need = document.querySelector("#panel [data-a=needLogin]");
  if (need) return [T("ログインが必要な動画でした。「ログインする」を押してください", "This video needs a login. Press “Log in”"), need];
  const u = at("url");
  if (u?.value && at("shade").hidden) return [T("「ダウンロード」を押してください", "Press “Download”"), document.querySelector("#main [data-a=send]")];
  if (jobs.some((j) => j.url === MEMBERS && !j.done && view(j).status !== "failed") && sites.find((x) => x.name === "sample")?.login === "valid") return [T("ログインを使って、動画を自動で取得しています", "Getting the video with your saved login")];
  return [T("見本", "Try a sample"), null, [["video", T("動画", "Video")], ["member", T("ログインが必要な動画", "Needs login")]]];
}
addEventListener("DOMContentLoaded", () => {
  const bar = at("demo"); let shown = "";
  const tick = () => {
    const [text, target, buttons = []] = guide();
    for (const e of document.querySelectorAll(".next")) if (e !== target) e.classList.remove("next");
    target?.classList.add("next");
    const html = `<div><p><b>${T("お試し版", "Demo")}</b>${T("・実際には保存されません", " · nothing is really saved")}</p><a href="../">${T("戻る", "Back")}</a></div><div role="status"><p class="step">${text}</p>${buttons.map(([k, l]) => `<button data-do="${k}">${l}</button>`).join("")}</div>`;
    if (html !== shown) { bar.innerHTML = shown = html; if (session) demoSite.paint(); }
  };
  tick(); setInterval(tick, 150);
  bar.addEventListener("mousedown", (e) => e.preventDefault());
  bar.addEventListener("click", (e) => { const b = e.target.closest("[data-do]"); if (b) { DO[b.dataset.do](); tick(); } });
  at("app").addEventListener("click", (e) => { if (e.target.closest("a.link")) e.preventDefault(); }, true);
  // 端末やパスワード管理アプリが、本物の ID とパスワードを入れたり覚えたりしないようにする
  new MutationObserver(() => { const a = at("c1"), b = at("c2"); if (!b || b.type !== "password") return;
    b.type = "text"; b.className = "mask"; for (const e of [a, b]) { e.name = "demo-" + e.id; e.autocomplete = "off"; e.setAttribute("data-1p-ignore", ""); e.setAttribute("data-lpignore", "true"); e.setAttribute("data-protonpass-ignore", "true"); }
    a.placeholder = DUMMY[0]; b.placeholder = DUMMY[1]; }).observe(at("sheet"), { childList: true });
});
})();
