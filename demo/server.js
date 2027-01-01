// お試しページの模擬サーバ。操作画面 (services/web/src) の通信に、このページの中だけで答える。外へは何も送らない。
// 操作画面に新しい通信を足したら、ROUTES にも足す。
(() => {
const realFetch = window.fetch.bind(window);
const now = () => Date.now() / 1000;
const ja = () => document.documentElement.lang !== "en";
// services/api/src/site_settings.py の INITIAL と同じ内容 (tests/test_landing.py で確かめる)
const INITIAL = {"options": "--format bv*+ba/best --merge-output-format mp4", "savedir": "", "namefield": "%(title)s [%(id)s]"};
const TTL = 30 * 86400;

// ---- 見本の動画 ----
const picture = (ground, body) => "data:image/svg+xml," + encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><rect width="320" height="180" fill="${ground}"/>${body}</svg>`);
const SNOW = { title: ["雪の日の山小屋", "Snowy cabin day"],
  picture: picture("#8fb4d6", '<path d="M0 130 80 50l60 60 60-76 120 100v46H0z" fill="#fff"/>') };
const STOVE = { title: ["薪ストーブの朝食", "Wood stove breakfast"],
  picture: picture("#5b3a29", '<path d="M130 150q-20-50 30-110 50 60 30 110z" fill="#ff9d3b"/>') };
const LIVE = { title: ["会員限定ライブ", "Members-only live"],
  picture: picture("#2f5d50", '<circle cx="220" cy="60" r="28" fill="#ffd27a"/><path d="M0 180 120 80l90 100z" fill="#1d3b33"/>') };
const videoUrl = (n) => `https://www.youtube.com/watch?v=sample-${n}`;
const MEMBERS_URL = demoSite.ORIGIN + "/watch/members-only", MEMBERS_SITE = "sample";

// ---- 状態。ページのメモリにだけ置き、読み込み直すと最初に戻る ----
let count = 1, sites = [], common = { ...INITIAL }, later = [], history = [], notifying = false, session = null;
const relogin = {};  // サイトの名前 → セッション更新の通知設定
const jobs = [{ id: "demo-0", url: videoUrl(0), video: STOVE, savedir: "youtube", at: now() - 900, done: now() - 840 }];

const siteOf = (name) => sites.find((s) => s.name === name);
const isMembers = (url) => { try { return new URL(url).origin === demoSite.ORIGIN; } catch { return false; } };
const titleOf = (video) => video.title[ja() ? 0 : 1];
function add(body) {
  const n = count++, video = isMembers(body.url) ? LIVE : n % 2 ? SNOW : STOVE;
  const job = { id: `demo-${n}`, url: body.url, video, savedir: body.savedir || "", at: now(), done: 0 };
  jobs.unshift(job);
  return job;
}
/** ジョブの今の様子。送ってからの秒数で決める: 解析 → 待機 → 映像 → 音声 → 結合 → 完了 */
function view(job) {
  const age = now() - job.at;
  const out = { id: job.id, url: job.url, savedir: job.savedir, created_at: job.at, finished_at: null, failed_count: 0,
    error: "", error_code: "", auth_profile: "", title: "", thumbnail: "" };
  const fetching = (stage, from, seconds, size) => {
    const done = (age - from) / seconds;
    return { ...out, status: "in_progress", progress: { stage, percent: done * 100, downloaded: size * done, speed: size / seconds, eta: Math.ceil(seconds * (1 - done)) } };
  };
  if (!job.done) {
    if (age < 2) return { ...out, status: "probing" };
    // 会員限定の見本は、ログインを保存するまで失敗する
    if (isMembers(job.url) && siteOf(MEMBERS_SITE)?.login !== "valid") {
      return { ...out, status: "failed", finished_at: job.at + 2, failed_count: 1, error_code: "login_required", auth_profile: MEMBERS_SITE };
    }
  }
  Object.assign(out, { title: titleOf(job.video), thumbnail: job.video.picture });
  if (job.done) return { ...out, status: "completed", finished_at: job.done };
  if (age < 4) return { ...out, status: "queued" };
  if (age < 16) return fetching("video", 4, 12, 180e6);
  if (age < 19) return fetching("audio", 16, 3, 12e6);
  if (age < 21) return { ...out, status: "in_progress", progress: { stage: "merge", percent: null } };
  job.done = job.at + 21;
  if (notifying) history.unshift({ kind: "completed", video: job.video, at: job.done });
  return view(job);
}

// ---- 応答 ----
/** 空の欄を規定値で埋める。 */
const filled = (s) => ({ ...s, ...Object.fromEntries(Object.entries(INITIAL).map(([k, v]) => [k, s[k] || v])),
  module: s.module || s.standard_module || null });
/** 送られた設定。モジュールは、JSON を base64 にしたもので届く。 */
const settingOf = ({ module, ...rest }) => ({ ...rest,
  module: module ? JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(module), (c) => c.charCodeAt(0)))) : null });
const fail = (status, message) => ({ status, message });
const sessionState = () => (session
  ? { state: "running", profile: session.profile, remaining: Math.max(0, Math.round(session.until - now())) } : { state: "idle" });
const reloginOf = (s) => ({ name: s.name, label: s.label, enabled: true, days_before: 3, time: "09:00", ...relogin[s.name] });
function jobList() {
  const list = jobs.map(view), counts = {};
  for (const j of list) counts[j.status] = (counts[j.status] || 0) + 1;
  return { jobs: list, counts, ttl: TTL };
}
function removeJobs(match) {
  const before = jobs.length;
  for (let i = before - 1; i >= 0; i--) if (match(jobs[i])) jobs.splice(i, 1);
  return { count: before - jobs.length };
}
function putSite(body, name) {
  if (!siteOf(name)) sites.push({ name, label: name, preset: false, start_url: null, login: "missing", updated_at: null, standard_module: null });
  Object.assign(siteOf(name), settingOf(body));
  return {};
}
function commit() {
  if (!demoSite.loggedIn()) {
    return fail(409, ja() ? "まだログインしていません。サイトの「ログイン」を押してから保存してください。"
      : "Not logged in yet. Press “Log in” on the site, then save.");
  }
  const { profile } = session;
  session = null;
  Object.assign(siteOf(profile), { login: "valid", updated_at: now() });
  return { profile, saved: 12 };
}
const ROUTES = [
  ["GET", /^\/settings$/, () => ({ initial: INITIAL, default: filled(common), sites: sites.map(filled) })],
  ["PUT", /^\/settings\/default$/, (body) => { common = settingOf(body); return {}; }],
  ["PUT", /^\/settings\/sites\/([^/]+)$/, putSite],
  ["DELETE", /^\/settings\/sites\/([^/]+)$/, (_, name) => { sites = sites.filter((s) => s.name !== name); return {}; }],
  ["GET", /^\/jobs$/, jobList],
  ["DELETE", /^\/jobs$/, () => removeJobs((j) => j.done)],
  ["DELETE", /^\/jobs\/([^/]+)$/, (_, id) => removeJobs((j) => j.id === id)],
  ["POST", /^\/download$/, (body) => ({ id: add(body).id })],
  ["POST", /^\/download\/retry$/, ({ ids }) => {
    for (const j of jobs) if (ids.includes(j.id)) Object.assign(j, { done: 0, at: now() - 2 });  // 待機中から始める
    return { count: ids.length };
  }],
  ["GET", /^\/schedule$/, () => later],
  ["POST", /^\/schedule$/, (body) => { later.push(body); return {}; }],
  ["POST", /^\/download\/scheduled$/, (body) => {
    const taken = later.splice(0, body.count === "all" ? later.length : body.count);
    taken.forEach(add);
    return { count: taken.length };
  }],
  ["GET", /^\/push\/key$/, () => ({ key: "AAEC" })],
  ["GET", /^\/push\/history$/, () => ({ items: history.map(({ kind, video, at }) => ({ kind, at, title: titleOf(video) })) })],
  ["GET", /^\/push\/relogin-settings$/, () => ({ sites: sites.map(reloginOf) })],
  ["PUT", /^\/push\/relogin-settings\/([^/]+)$/, (body, name) => { relogin[name] = body; return reloginOf(siteOf(name)); }],
  ["POST", /^\/push\/subscriptions$/, () => { notifying = true; return {}; }],
  ["DELETE", /^\/push\/subscriptions$/, () => { notifying = false; return {}; }],
  ["GET", /^\/login\/session$/, sessionState],
  ["POST", /^\/login\/session$/, ({ profile }) => { demoSite.reset(); session = { profile, until: now() + 3600 }; return sessionState(); }],
  ["DELETE", /^\/login\/session$/, () => { session = null; return {}; }],
  ["POST", /^\/login\/session\/commit$/, commit],
  ["DELETE", /^\/login\/profiles\/([^/]+)$/, () => ({})],
];

// サイトの一覧は、本物と同じ定義から作る (公開の前に build-landing.py が隣に置く)
const loaded = Promise.all(["presets.json", "site_modules.json"].map((f) => realFetch(f).then((r) => r.json())))
  .then(([{ presets }, modules]) => {
    const site = (s) => ({ ...INITIAL, preset: true, login: "missing", updated_at: null, standard_module: modules[s.name] ?? null, ...s, savedir: s.name });
    sites = [{ name: MEMBERS_SITE, label: "SAMPLE TV", domains: [new URL(demoSite.ORIGIN).hostname], start_url: demoSite.ORIGIN + "/login" }, ...presets].map(site);
  });
window.fetch = async (path, { method = "GET", body } = {}) => {
  await loaded;
  const { pathname } = new URL(path, location.origin);
  for (const [m, pattern, answer] of ROUTES) {
    const hit = m === method && pathname.match(pattern);
    if (!hit) continue;
    const result = answer(body ? JSON.parse(body) : {}, hit[1] && decodeURIComponent(hit[1]));
    return new Response(JSON.stringify(result), { status: result.message ? result.status : 200 });
  }
  console.error(`お試しページが知らない通信です: ${method} ${pathname}`);
  return new Response(JSON.stringify({ message: ja() ? "お試しでは使えません。" : "Not available in this demo." }), { status: 501 });
};

// ---- 通知: 端末の許可は求めず、登録もしない ----
const replace = (target, key, value) => Object.defineProperty(target, key, { value, configurable: true });
let subscription = null;
const pushManager = {
  getSubscription: async () => subscription,
  subscribe: async () => (subscription = { endpoint: "demo", options: { applicationServerKey: new Uint8Array([0, 1, 2]) },
    toJSON: () => ({ endpoint: "demo" }), unsubscribe: async () => { subscription = null; } }),
};
const registration = { pushManager };
replace(window, "PushManager", class {});
replace(window, "Notification", { permission: "default", requestPermission: async () => (Notification.permission = "granted") });
replace(navigator, "serviceWorker", { ready: Promise.resolve(registration), register: async () => registration,
  getRegistration: async () => registration, addEventListener() {}, startMessages() {} });
// iPhone で通知のタブを出すため、ホーム画面から開いたことにする。navigator.standalone は、戻る操作にも関わるので変えない
const realMatchMedia = window.matchMedia.bind(window);
window.matchMedia = (query) => (query === "(display-mode: standalone)" ? { matches: true } : realMatchMedia(query));

/** 案内 (guide.js) が使うもの。 */
window.demoServer = {
  MEMBERS_URL, videoUrl: () => videoUrl(count),
  /** 保存したログインで、会員限定の見本を取得している途中か。 */
  usingLogin: () => siteOf(MEMBERS_SITE)?.login === "valid" && jobs.some((j) => isMembers(j.url) && !j.done),
};
})();
