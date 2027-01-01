// お試しページの模擬サーバ。本物の操作画面 (services/web/src) の通信を、このページの中だけで受け答えする。外へは何も送らない
(() => {
const realFetch = window.fetch.bind(window), now = () => Date.now() / 1000, ja = () => document.documentElement.lang !== "en";
const INITIAL = { options: "--format bv*+ba/best --merge-output-format mp4", savedir: "", namefield: "%(title)s [%(id)s]" };
const pic = (a, b, shape) => "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><rect width="320" height="180" fill="${a}"/>${shape.replaceAll("$", b)}</svg>`);
const PICS = [pic("#8fb4d6", "#fff", '<path d="M0 130 80 50l60 60 60-76 120 100v46H0z" fill="$"/>'), pic("#5b3a29", "#ff9d3b", '<path d="M130 150q-20-50 30-110 50 60 30 110z" fill="$"/>'), pic("#2f5d50", "#ffd27a", '<circle cx="220" cy="60" r="28" fill="$"/><path d="M0 180 120 80l90 100z" fill="#1d3b33"/>')];
const TITLES = [["雪の日の山小屋", "Snowy cabin day"], ["薪ストーブの朝食", "Wood stove breakfast"], ["月夜のキャンプ", "Camping under the moon"]];
const url = (n) => `https://www.youtube.com/watch?v=sample-${n}`;
let seq = 1, sites = [], relogin = [], history = [], later = [], notifying = false, base = { ...INITIAL };
const jobs = [{ id: "s0", url: url(0), pic: 1, title: TITLES[1], savedir: "youtube", created_at: now() - 900, done: now() - 840 }];
// 経過した秒数から、ジョブの今の様子を決める: 解析 → 待機 → 映像 → 音声 → 結合 → 完了
function view(j) {
  const e = now() - j.created_at, out = { id: j.id, url: j.url, savedir: j.savedir, created_at: j.created_at, finished_at: null, failed_count: 0, error: "", error_code: "", auth_profile: "", title: "", thumbnail: "" };
  if (!j.done && e < 2) return { ...out, status: "probing" };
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
const add = (body) => { const n = seq++, k = (n - 1) % 3, j = { id: "s" + n, url: body.url, pic: k, title: TITLES[k], savedir: body.savedir || "", created_at: now() }; jobs.unshift(j); return j; };
const fill = (s) => ({ ...s, ...Object.fromEntries(Object.entries(INITIAL).map(([k, v]) => [k, s[k] || v])), module: s.module || s.standard_module || null });
const unpack = (b) => { const { module, ...rest } = b; return { ...rest, module: module ? JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(module), (c) => c.charCodeAt(0)))) : null }; };
const ready = (async () => {
  const [{ presets }, mods] = await Promise.all(["presets.json", "site_modules.json"].map((f) => realFetch(f).then((r) => r.json())));
  const standard = mods.modules ?? mods;
  sites = presets.map((p) => ({ ...p, ...INITIAL, preset: true, login: p.name === "niconico" ? "valid" : "missing", updated_at: null, standard_module: standard[p.name] ?? null, savedir: p.name }));
  relogin = [{ name: "niconico", label: "ニコニコ", enabled: false, days_before: 3, time: "09:00" }];
})();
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
  ["GET", /^\/login\/session$/, () => ({ state: "idle" })],
  ["POST", /^\/login\/session$/, () => [501, ja() ? "お試しではログインできません。本物では、ここにサイトのログイン画面が出ます。" : "Login is not available in this demo. In the real app, the site's login page opens here."]],
];
window.fetch = async (path, o = {}) => {
  await ready;
  const method = o.method || "GET", p = new URL(path, location).pathname;
  for (const [m, re, work] of ROUTES) { const hit = m === method && String(path).startsWith("/") && p.match(re); if (hit) {
    const r = work(o.body ? JSON.parse(o.body) : {}, hit[1] && decodeURIComponent(hit[1]));
    return Array.isArray(r) && r[0] === 501 ? Response.json({ message: r[1] }, { status: 501 }) : Response.json(r);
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
// 帯
addEventListener("DOMContentLoaded", () => {
  const bar = document.getElementById("demo");
  const text = () => { const [b, s, f, c] = ja() ? ["お試し版", "実際には保存されません", "見本のURL", "戻る"] : ["Demo", "Nothing is really saved", "Sample URL", "Back"];
    bar.innerHTML = `<p><b>${b}</b>${s}</p><button>${f}</button><a href="../">${c}</a>`; };
  text(); new MutationObserver(text).observe(document.documentElement, { attributeFilter: ["lang"] });
  bar.addEventListener("click", (e) => { if (!e.target.closest("button")) return;
    if (!document.getElementById("url")) document.querySelector("#nav [data-v=add]").click();
    const u = document.getElementById("url"); if (!u) return; u.value = url(seq); u.dispatchEvent(new Event("input", { bubbles: true })); });
  document.getElementById("app").addEventListener("click", (e) => { if (e.target.closest("a.link")) e.preventDefault(); }, true);
});
})();
