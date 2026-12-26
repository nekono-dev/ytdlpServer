// 操作画面: ダウンロード・状況・サイトの 3 つのタブと、サイトの編集、下から開く欄。
import { api } from "./api.js";
import * as login from "./login.js";
import { lang, setLang, t } from "./i18n.js";
import { cancel, close, open, swipe } from "./gesture.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const PATHS = {
  add: "M12 4v11M7 11l5 5 5-5M5 20h14", jobs: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  sites: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4", x: "M6 6l12 12M18 6L6 18", back: "M15 5l-7 7 7 7", next: "M9 6l6 6-6 6",
};
const icon = (n, size = 24) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[n]}"/></svg>`;

const DEFAULT = "*";  // 「その他のサイト」を表す、画面の中だけの名前(プロファイル名には使えない文字)
const POLL = 3000;
const AUDIO = "-x --audio-format m4a";
// 3 つ目が同じ項目は同時に使わない(音声だけにすると mp4 の指定は結果に残らない)
const QUICK = [["mp4 にまとめる", "--merge-output-format mp4", "form"], ["音声だけ保存する", AUDIO, "form"],
  ["日本語字幕も保存する", "--write-subs --sub-langs ja"], ["サムネイルを埋め込む", "--embed-thumbnail"]];
// サーバが自動で付けるオプションのうち、取得の結果に関わるもの。空の欄に薄く示すだけで、送らない
const AUTO = ["--no-playlist", "--extractor-args youtube:player_client=default,mweb", "--extractor-args youtubepot-bgutilhttp:…", "--js-runtimes node"];
const STATUS = { probing: ["解析中", "sub"], queued: ["待機中", "sub"], in_progress: ["実行中", ""], completed: ["完了", "done"] };
const FILTERS = [["all", "すべて"], ["busy", "進行中"], ["failed", "失敗"], ["completed", "完了"]];
const KEYS = ["name", "domains", "options", "savedir", "namefield"];

const S = {
  tab: "add", url: "", msg: "", once: null, before: null, filter: "all", edit: null, orig: null, sheet: "", busy: false,
  initial: null,  // サイトの設定の規定値。空の欄はこの値になる
  sites: null, listed: { jobs: [], counts: {} }, jobs: [], counts: {}, later: [], error: "",
  ttl: 30 * 86400,     // 記録を残す秒数
  erased: new Set(),   // 画面から消した記録の id。一覧と件数から除く
  erasing: "",         // そのうち、まだ取り消せるもの(サーバには送っていない)
  watch: "",      // 直前に送った受け付けの id。ログインが必要なら、その場で案内する
  need: null,     // ログインの案内の対象 { name, url }
  startUrl: "",   // login_url で示された、ログインを始める URL
  loginAfterSave: false, running: false,
};

// ---- サイト ----
const siteOf = (name) => S.sites.find((s) => s.name === name);
const hostOf = (url) => { try { const u = new URL(url); return /^https?:$/.test(u.protocol) ? u.hostname.toLowerCase().replace(/\.$/, "") : ""; } catch { return ""; } };
/** URL に合うサイト。複数が合えば、最も長いドメインのもの。URL でなければ null。 */
function match(url) {
  const host = hostOf(url);
  if (!host) return null;
  let best = siteOf(DEFAULT), length = 0;
  for (const s of S.sites) for (const d of s.domains) {
    if (d.length > length && (host === d || host.endsWith("." + d))) { best = s; length = d.length; }
  }
  return best;
}
const SEP = () => (lang === "ja" ? "・" : " · ");
/** 画面に出すサイトの名前。 */
const labelOf = (s) => t(s.label);
const words = (s) => ` ${s.trim().replace(/\s+/g, " ")} `;
const has = (options, part) => words(options).includes(` ${part} `);
const flip = (options, part) => (has(options, part) ? words(options).replace(` ${part} `, " ") : words(options) + part).trim();
function summary(o) {
  const names = QUICK.filter(([, v]) => has(o.options, v)).map(([l]) => t(l));
  const rest = [...QUICK.map(([, v]) => v), S.initial.options].reduce((s, v) => (has(s, v) ? flip(s, v) : s), o.options).trim();
  return [...names, rest && t("追加のオプションあり"), o.savedir ? t("保存先 {0}", o.savedir) : t("保存先の直下")].filter(Boolean).join(SEP());
}
const loginText = (s) => s.login === "valid" ? `<span class="done">${t("ログイン済み")}</span>`
  : s.login === "expired" ? `<span class="err">${t("ログイン切れ")}</span>` : t("ログインなし");
/** 編集用の写し。ドメインは 1 行の文字にする。 */
const draftOf = (s) => ({ ...s, domains: s.domains.join(", ") });
const dirty = () => S.edit && KEYS.some((k) => S.edit[k] !== S.orig[k]);

// ---- 表示 ----
function time(sec) {
  if (!sec) return "";
  const d = new Date(sec * 1000), hm = d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
  return d.toDateString() === new Date().toDateString() ? hm : `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}
function jobRow(j) {
  const failed = j.status === "failed", needsLogin = failed && j.error_code === "login_required";
  const meta = [t(match(j.url)?.label ?? ""), time(j.finished_at || j.created_at), j.savedir ? t("保存先 {0}", j.savedir) : t("保存先の直下")].filter(Boolean)
    .map((s, i, a) => `<span class="unit">${esc(s + (i < a.length - 1 ? SEP() : ""))}</span>`).join("");
  const error = t(j.error || "失敗しました");
  const reason = needsLogin ? t("ログインが必要です") : j.failed_count > 1 ? t("{0}（{1} 回失敗）", error, j.failed_count) : error;
  const action = !failed ? `<span class="st ${STATUS[j.status]?.[1] ?? "sub"}">${esc(t(STATUS[j.status]?.[0] ?? j.status))}</span>`
    : needsLogin ? `<button class="act go" data-a="loginFor" data-v="${esc(j.id)}">${t("ログイン")}</button>`
      : `<button class="act" data-a="retry" data-v="${esc(j.id)}">${t("再試行")}</button>`;
  // URL でないもの (検索の指定など) は、リンクにしない
  const link = hostOf(j.url) ? `<a class="link one" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer">${esc(j.url.replace(/^https?:\/\/(www\.)?/i, ""))}</a>`
    : `<span class="sub one">${esc(j.url)}</span>`;
  const main = (extra, button) => `<div class="row${extra}" data-id="${esc(j.id)}">${j.thumbnail ? `<img class="thumb" src="${esc(j.thumbnail)}" alt="" loading="lazy">` : ""}<div>${j.title ? `<b>${esc(j.title)}</b>` : ""}<span class="sub">${meta}</span>${link}${failed ? `<div class="sub err">${esc(reason)}</div>` : ""}</div>${action}${button}</div>`;
  if (group(j) === "busy") return main("", "");
  // 左へスワイプすると、後ろの「消す」が見える。ボタンは、スワイプできないときのためのもの
  return `<div class="slot"><span class="behind" aria-hidden="true">${t("消す")}</span>${main(" erasable", `<button class="erase" data-a="erase" data-v="${esc(j.id)}" aria-label="${esc(t("{0} の記録を消す", j.title || j.url))}">${icon("x", 20)}</button>`)}</div>`;
}
const group = (j) => (j.status === "failed" || j.status === "completed" ? j.status : "busy");
const countOf = (k) => { const c = S.counts, busy = (c.probing || 0) + (c.queued || 0) + (c.in_progress || 0);
  return k === "busy" ? busy : k === "all" ? busy + (c.failed || 0) + (c.completed || 0) : c[k] || 0; };
const retryable = () => S.jobs.filter((j) => j.status === "failed" && j.error_code !== "login_required");
const listBox = (rows) => rows.length ? `<div class="list">${rows.map(jobRow).join("")}</div>` : `<p class="sub">${t("ありません。")}</p>`;

// 3 秒ごとに変わる部分。ここだけを差し替え、入力中の欄とスクロールの位置を保つ
const LIVE = {
  recent: () => `<h2>${t("最近")}</h2>${listBox(S.jobs.slice(0, 3))}`,
  status: () => `<div class="seg" role="group" aria-label="${t("絞り込み")}">${FILTERS.map(([k, l]) =>
    `<button data-a="filter" data-v="${k}" aria-pressed="${S.filter === k}">${t(l)} ${countOf(k)}</button>`).join("")}</div>
${listBox(S.jobs.filter((j) => S.filter === "all" || group(j) === S.filter))}
${["all", "failed"].includes(S.filter) && retryable().length ? `<button class="full" data-a="retry" data-v="">${t("失敗をすべて再試行")}</button>` : ""}
${["all", "completed"].includes(S.filter) && countOf("completed") ? `<button class="full" data-a="sheet" data-v="wipe">${t("完了をすべて消す")}</button>` : ""}
<p class="sub">${t("記録は {0} 日で消えます。保存した動画は消えません。", Math.max(1, Math.round(S.ttl / 86400)))}</p>`,
  waiting: () => S.later.length ? `<button class="row card" data-a="sheet" data-v="later"><span><b>${t("後で実行 {0} 件", S.later.length)}</b><span class="sub">${t("まとめてダウンロードします")}</span></span>${icon("next", 20)}</button>` : "",
};
const live = (k) => `<div data-live="${k}">${LIVE[k]()}</div>`;

const quickList = (o) => `<div class="list">${QUICK.map(([l, v], i) => `<button class="row" role="switch" aria-checked="${has(o.options, v)}" data-a="quick" data-v="${i}"><span>${t(l)}</span><span class="sw"></span></button>`).join("")}</div>`;
const autoText = () => [t("自動で付くオプション:"), S.initial.options, ...AUTO, t("--cookies（ログインを保存したサイト）")].join("\n");
// サイトの設定と「今回だけ変える」で、同じ欄を使う
const fields = (o) => `<h2>${t("オプション")}</h2>${quickList(o)}
<label for="f-options">${t("オプションを直接書く")}</label><textarea id="f-options" rows="8" data-k="options" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${autoText()}">${esc(o.options)}</textarea>
<label for="f-savedir">${t("保存先のフォルダ")}</label><input id="f-savedir" data-k="savedir" autocomplete="off" value="${esc(o.savedir)}" placeholder="${t("空なら保存先の直下")}">
<label for="f-namefield">${t("ファイル名")}</label><input id="f-namefield" data-k="namefield" autocomplete="off" autocapitalize="off" spellcheck="false" value="${esc(o.namefield)}" placeholder="${esc(t("空なら {0}", S.initial.namefield))}">`;

function siteLine() {
  const s = match(S.url);
  if (!s) return S.url ? `<p class="sub err">${t("http:// か https:// で始まる URL を入れてください。")}</p>` : "";
  return `<button class="row card" data-a="once"><span><b>${esc(t("{0} の設定", labelOf(s)))}${S.once ? `<span class="mark">${t("（今回だけ変更）")}</span>` : ""}</b><span class="sub">${esc(summary(S.once || s))}</span></span><span class="mark st">${t("変更")}</span></button>`;
}

const langSwitch = () => `<div class="lang" role="group" aria-label="${t("表示する言語")}">${[["ja", "JA", "日本語"], ["en", "EN", "English"]].map(([k, l, name]) =>
  `<button data-a="lang" data-v="${k}" lang="${k}" aria-label="${name}" aria-pressed="${lang === k}">${l}</button>`).join("")}</div>`;

const VIEWS = {
  add: () => `<div class="top title"><h1>${t("ダウンロード")}</h1>${langSwitch()}</div>
<div class="url"><input id="url" type="url" inputmode="url" autocomplete="off" aria-label="${t("動画の URL")}" placeholder="${t("動画の URL を貼り付け")}" value="${esc(S.url)}"><button id="clear" data-a="clear" aria-label="${t("URL を消す")}" ${S.url ? "" : "hidden"}>${icon("x", 22)}</button></div>
<div id="line">${siteLine()}</div><p id="msg" class="err" role="alert" ${S.msg ? "" : "hidden"}>${esc(S.msg)}</p>
<div class="btns"><button class="go wide" data-a="send" ${S.busy ? "disabled" : ""}>${t("ダウンロード")}</button><button data-a="later" ${S.busy ? "disabled" : ""}>${t("後で実行に入れる")}</button></div>
${live("recent")}`,
  jobs: () => `<h1>${t("状況")}</h1>${live("waiting")}${live("status")}`,
  sites: () => `<h1>${t("サイト")}</h1><div class="list">${S.sites.map((s) => `<button class="row" data-a="edit" data-v="${esc(s.name)}"><span><b>${esc(labelOf(s))}</b><span class="sub one">${esc(summary(s))}</span>${s.name === DEFAULT ? "" : `<span class="sub">${loginText(s)}</span>`}</span>${icon("next", 20)}</button>`).join("")}</div>
<button class="full" data-a="edit" data-v="">${t("＋ サイトを追加")}</button>`,
  edit: () => {
    const e = S.edit, isDefault = e.name === DEFAULT;
    const top = isDefault ? `<p class="sub">${t("どのサイトにも合わない URL で使います。")}</p>`
      : e.isNew ? `<label for="f-name">${t("名前（英数字・-・_）")}</label><input id="f-name" data-k="name" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${t("例: example")}" value="${esc(e.name)}">`
        : `<div class="list"><div class="row"><div><b>${t("ログイン")}</b><span class="sub">${loginText(e)}</span></div><button class="act ${e.login === "expired" ? "go" : ""}" data-a="login" data-v="${esc(e.name)}">${t(e.login === "missing" ? "ログインする" : "ログインし直す")}</button></div></div>`;
    return `<div class="head"><button data-a="back" aria-label="${t("サイトの一覧へ戻る")}">${icon("back")}</button><h1>${e.isNew ? t("サイトを追加") : esc(labelOf(e))}</h1></div>
${top}${isDefault ? "" : `<label for="f-domains">${t("対象のドメイン（複数なら「,」で区切る）")}</label><input id="f-domains" data-k="domains" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${t("例: example.com")}" value="${esc(e.domains)}">`}
${fields(e)}${isDefault || e.isNew || e.preset ? "" : `<button class="full err" data-a="sheet" data-v="del">${t("このサイトを削除")}</button>`}`;
  },
};

const SHEETS = {
  once: () => {
    const logins = S.sites.filter((s) => s.login === "valid" || s.login === "expired");
    return `<div class="top"><h1>${t("今回だけ変える")}</h1><button data-a="cancel">${t("キャンセル")}</button></div>${fields(S.once)}
${logins.length ? `<label for="f-auth">${t("使うログイン")}</label><select id="f-auth" data-k="auth"><option value="">${t("自動（URL のサイトから選ぶ）")}</option>${logins.map((s) => `<option value="${esc(s.name)}" ${S.once.auth === s.name ? "selected" : ""}>${esc(labelOf(s))}</option>`).join("")}</select>` : ""}
<label class="row card check"><input id="f-keep" type="checkbox" data-k="keep" ${S.once.keep ? "checked" : ""}><span>${esc(t("{0} の設定にも反映する", labelOf(match(S.url))))}<span class="sub">${t(logins.length ? "次からも使います（使うログインは今回だけ）" : "次からも使います")}</span></span></label>
<div class="btns"><button class="go wide" data-a="decide">${t("決定")}</button><button data-a="reset">${t("サイトの設定に戻す")}</button></div>`;
  },
  need: () => `<h1>${esc(t("{0} のログインが必要です", t(siteOf(S.need.name)?.label || hostOf(S.need.url))))}</h1><p>${t("ログインすると、送った URL をもう一度実行します。")}</p>
<div class="btns"><button class="go wide" data-a="needLogin">${t("ログインする")}</button><button data-a="cancel">${t("閉じる")}</button></div>`,
  first: () => `<h1>${esc(t("{0} にログインする", labelOf(siteOf(S.need.name))))}</h1><p>${t("ログインを始めるページの URL を入れてください。")}</p>
<label for="f-start">URL</label><input id="f-start" type="url" autocomplete="off" value="${esc(S.startUrl || "https://" + siteOf(S.need.name).domains[0] + "/")}">
<div class="btns"><button class="go wide" data-a="startFirst">${t("ログイン用のブラウザを開く")}</button><button data-a="cancel">${t("閉じる")}</button></div>`,
  later: () => `<h1>${t("後で実行 {0} 件", S.later.length)}</h1><div class="list">${S.later.map((r) => `<div class="row"><span class="one">${esc(r.url)}</span></div>`).join("")}</div>
<div class="btns"><button class="go wide" data-a="runLater" data-v="all">${t("すべて実行")}</button>${S.later.length > 1 ? `<button data-a="runLater" data-v="1">${t("先頭の 1 件だけ実行")}</button>` : ""}<button data-a="cancel">${t("閉じる")}</button></div>`,
  wipe: () => `<h1>${t("完了 {0} 件の記録を消しますか？", countOf("completed"))}</h1><p>${t("保存した動画は消えません。消した記録は元に戻せません。")}</p><div class="btns"><button class="err wide" data-a="wipe">${t("すべて消す")}</button><button data-a="cancel">${t("やめる")}</button></div>`,
  del: () => `<h1>${esc(t("{0} を削除しますか？", labelOf(S.edit)))}</h1><p>${t("設定と、保存した cookie が消えます。")}</p><div class="btns"><button class="err wide" data-a="remove">${t("削除する")}</button><button data-a="cancel">${t("やめる")}</button></div>`,
};

function draw(top) {
  const main = $("main"), y = main.scrollTop, panelY = $("panel").scrollTop;
  // ログイン中は、ほかの入力欄を取り除く。パスワードマネージャがカードの欄を見分けられなくなるため
  $("app").hidden = S.running;
  main.innerHTML = S.running ? "" : S.sites ? VIEWS[S.tab]()
    : `<h1>ytdlp Server</h1><p class="${S.error ? "err" : "sub"}">${esc(S.error || t("読み込んでいます…"))}</p>${S.error ? `<button class="full" data-a="reload">${t("読み込み直す")}</button>` : ""}`;
  main.scrollTop = top ? 0 : y;
  const editing = S.tab === "edit";
  main.classList.toggle("swipe", editing);
  $("foot").hidden = !editing;
  $("nav").classList.toggle("off", editing);
  drawUnder();
  $("shade").hidden = !S.sheet;
  $("panel").innerHTML = S.sheet && !S.running ? '<div class="grab"></div>' + SHEETS[S.sheet]() : "";
  $("panel").scrollTop = panelY;
  drawNav();
}
/** スワイプしたときに後ろに見える、移る先の画面を描く。省略時は、編集の画面の後ろの一覧か、無し。 */
function drawUnder(tab = S.tab === "edit" ? "sites" : "") {
  const under = $("under");
  under.hidden = !tab;
  under.innerHTML = tab && !S.running ? VIEWS[tab]() : "";
  for (const e of under.querySelectorAll("[id]")) e.removeAttribute("id");  // 前の画面と同じ id を 2 つ置かない
}
const TABS = [["add", "ダウンロード"], ["jobs", "状況"], ["sites", "サイト"]];
function drawNav() {
  const failed = S.counts.failed || 0, current = S.tab === "edit" ? "sites" : S.tab;
  $("nav").innerHTML = TABS.map(([k, l]) =>
    `<button data-a="tab" data-v="${k}" ${current === k ? 'aria-current="page"' : ""}>${icon(k)}${t(l)}${k === "jobs" && failed ? `<i aria-label="${t("失敗 {0} 件", failed)}">${failed}</i>` : ""}</button>`).join("");
}
const shown = new WeakMap();
function drawLive() {
  if (!swiping()) for (const e of document.querySelectorAll("#main [data-live]")) {  // 動かしている行を途中で消さない
    const html = LIVE[e.dataset.live]();
    if (shown.get(e) !== html) { e.innerHTML = html; shown.set(e, html); }  // 変わらなければ触らず、押している途中のボタンを消さない
  }
  drawNav();
}

let noticeTimer = 0;
/** 知らせを出す。seconds が 0 なら、次の操作まで出したままにする。 */
function notice(text, action, seconds = action ? 6 : 4) {
  settle();
  $("notice").innerHTML = `<span>${esc(text)}</span>${action ? `<button data-a="${action[0]}" data-v="${action[1]}">${action[2]}</button>` : ""}`;
  $("notice").hidden = false;
  clearTimeout(noticeTimer); if (seconds) noticeTimer = setTimeout(hideNotice, seconds * 1000);
}
function hideNotice() { settle(); clearTimeout(noticeTimer); $("notice").hidden = true; $("notice").textContent = ""; }
/** 失敗を知らせる。アプリとして開くと再読み込みのボタンが無いため、認証の期限切れでは代わりを出す。 */
const tell = (e) => (e.expired ? notice(e.message, ["reload", "", t("読み込み直す")], 0) : notice(e.message));
const see = () => ["tab", "jobs", t("状況を見る")];

// ---- サーバとのやり取り ----
async function loadSettings() {
  const { initial, default: d, sites } = await api("GET", "/settings");
  S.initial = initial;
  S.sites = [...sites, { ...d, name: DEFAULT, label: "その他のサイト", domains: [], login: "", preset: true }];
  S.error = "";
}
/** サーバの一覧から、画面で消したものを除く。 */
function showJobs() {
  const { jobs, counts } = S.listed;
  S.jobs = jobs.filter((j) => !S.erased.has(j.id));
  S.counts = { ...counts };
  for (const j of jobs) if (S.erased.has(j.id)) S.counts[j.status]--;
}
async function loadJobs() {
  const r = await api("GET", "/jobs");
  S.listed = r; S.ttl = r.ttl ?? S.ttl;
  showJobs();
  const sent = S.watch && S.jobs.find((j) => j.id === S.watch);
  // 受け付けは、解析に成功すると一覧から消えてジョブに変わる
  if (S.watch && sent?.status !== "probing") S.watch = "";
  if (sent?.error_code === "login_required" && !S.sheet && !S.running && S.tab !== "edit") {
    S.need = { name: sent.auth_profile || "", url: sent.url };
    openSheet("need");
  }
}
const loadLater = async () => { S.later = await api("GET", "/schedule"); };
let polling = false;
async function poll() {
  if (polling || document.hidden || S.running || !S.sites) return;
  polling = true;
  try { await loadJobs(); if (S.tab === "jobs" && !S.sheet) await loadLater(); drawLive(); }
  catch (e) { if (e.expired && $("notice").hidden) tell(e); /* ほかは、次の回で取り直す */ }
  finally { polling = false; }
}
/** 操作の結果を待つ間、二重に押せないようにする。失敗は知らせに出す。 */
async function run(work, fail = tell) {
  if (S.busy) return;
  S.busy = true;
  try { await work(); } catch (e) { S.busy = false; fail(e); }
  finally { S.busy = false; }
}

// ---- 下から開く欄とサイトの編集 ----
function openSheet(name) {
  S.sheet = name; hideNotice(); draw(); $("panel").scrollTop = 0;
  open(() => { if (name === "once") S.once = S.before; S.sheet = ""; draw(); });
}
function closeSheet() { S.sheet = ""; close(); }
function openEdit(site) {
  S.edit = site; S.orig ??= { ...site }; S.tab = "edit"; hideNotice(); draw(true);
  open(() => {
    const left = dirty() && [S.edit, S.orig];
    leaveEdit("sites");
    if (left) { S.left = left; notice(t("変更を保存せずに戻りました。"), ["resume", "", t("編集に戻る")]); }
  });
}
function leaveEdit(tab) { S.edit = S.orig = null; S.tab = tab; S.loginAfterSave = false; draw(true); }
const newSite = (name = "", domain = "") => ({ isNew: true, name, label: name, domains: domain, ...S.initial, login: "missing", preset: false });
const splitDomains = (s) => s.split(/[\s,、]+/).filter(Boolean).map((d) => d.toLowerCase());

// ---- ログイン ----
function startLogin(name, url = "") {
  const site = siteOf(name);
  if (!site) {
    // 一覧に無いサイトは、先に設定を作ってもらう
    const host = hostOf(url).replace(/^www\./, "");
    if (S.tab === "edit") { close(); leaveEdit("sites"); }
    S.startUrl ||= url && new URL(url).origin + "/";
    openEdit(newSite(name || host.split(".").at(-2) || host, host));
    S.loginAfterSave = true;
    notice(t("サイトを保存すると、ログインへ進みます。"));
    return;
  }
  S.need = { name, url };
  if (!site.start_url) { openSheet("first"); return; }
  openBrowser(name);
}
const openBrowser = (name, url) => run(async () => {
  notice(t("ログイン用のブラウザを開いています…"));
  await login.start(name, url);
  hideNotice();
});

/** サイトの設定を保存する。「その他のサイト」にはドメインが無い。 */
async function putSettings(name, o, domains) {
  const body = { options: o.options.trim(), savedir: o.savedir.trim(), namefield: o.namefield.trim() };
  if (name === DEFAULT) await api("PUT", "/settings/default", body);
  else await api("PUT", "/settings/sites/" + encodeURIComponent(name), { ...body, domains });
  await loadSettings();
}
/** 「今回だけ変える」の決定。印があれば、サイトの設定にも保存する。 */
async function decide() {
  const o = S.once;
  if (!o.keep) { closeSheet(); draw(); return; }
  await run(async () => {
    await putSettings(o.name, o, o.domains);
    // 保存を待つ間に閉じられていたら、画面はそのままにする
    if (S.sheet === "once") {
      S.once = o.auth ? { ...siteOf(o.name), auth: o.auth } : null;
      closeSheet();
    }
    notice(t("保存しました。"));
  });
  if (S.sheet !== "once") draw();  // 断られたときは、欄をそのまま残す
}

async function saveSite() {
  let next = "";
  await run(async () => {
    const e = S.edit;
    let domains;
    if (e.name !== DEFAULT) {
      const name = e.name.trim();
      if (!/^[A-Za-z0-9_-]{1,64}$/.test(name)) throw new Error(t("名前は、英数字・-・_ で 64 文字までにしてください。"));
      if (e.isNew && siteOf(name)) throw new Error(t("同じ名前のサイトがあります。"));
      domains = splitDomains(e.domains);
      if (!domains.length) throw new Error(t("対象のドメインを入れてください。"));
    }
    await putSettings(e.name.trim(), e, domains);
    if (S.loginAfterSave) next = e.name.trim();
    close(); leaveEdit("sites");
    notice(t("保存しました。"));
  });
  if (next) startLogin(next);
}

const removeSite = () => run(async () => {
  const name = encodeURIComponent(S.edit.name), missing = (e) => { if (e.status !== 404) throw e; };
  // ログイン操作中なら browser が断る。そのときは設定も残す
  await api("DELETE", "/login/profiles/" + name).catch(missing);
  await api("DELETE", "/settings/sites/" + name).catch(missing);
  await loadSettings();
  S.sheet = ""; close(2); leaveEdit("sites");
  notice(t("削除しました。"));
});

// ---- 記録の削除 ----
/** 一覧から隠し、「取り消す」を出す。サーバへは、知らせが消えるときに送る。 */
function erase(id) {
  notice(t("記録を消しました。"), ["undo", "", t("取り消す")]);  // 先に消した記録があれば、ここで確定する
  S.erasing = id; S.erased.add(id);
  showJobs(); drawLive();
}
/** 取り消せる時間を終え、サーバの記録を消す。 */
function settle() {
  const id = S.erasing;
  if (!id) return;
  S.erasing = "";
  // keepalive: 画面を閉じた後でも送り切る
  api("DELETE", "/jobs/" + encodeURIComponent(id), undefined, { keepalive: true }).catch((e) => {
    if (e.status === 404) return;  // すでに消えている
    S.erased.delete(id); showJobs(); drawLive(); tell(e);
  });
}
const wipe = () => run(async () => {
  const { count } = await api("DELETE", "/jobs?status=completed");
  if (S.sheet === "wipe") closeSheet();
  await loadJobs().catch(() => {});
  draw(); notice(t("{0} 件の記録を消しました。", count));
});

// ---- 送信 ----
function request() {
  const site = match(S.url);
  if (!site) throw new Error(t(S.url ? "http:// か https:// で始まる URL を入れてください。" : "URL を入れてください。"));
  const o = S.once || site, body = { url: S.url };
  for (const [k, initial] of Object.entries(S.initial)) {
    const value = o[k].trim() || initial;
    if (value) body[k] = value;
  }
  if (S.once?.auth) body.auth_profile = S.once.auth;
  return body;
}
function submit(send) {
  S.msg = "";
  const work = run(async () => { await send(request()); S.url = ""; S.once = null; }, (e) => { S.msg = e.message; if (e.expired) tell(e); });
  draw();
  return work.then(() => draw());
}
const retry = (ids) => run(async () => { await api("POST", "/download/retry", { ids }); await loadJobs(); drawLive(); notice(t("再試行します。")); });

// ---- 操作 ----
const target = () => (S.sheet === "once" ? S.once : S.edit);
const ACTIONS = {
  reload: () => location.reload(),
  lang: (v) => {
    setLang(v); S.msg = ""; hideNotice(); draw();
    document.querySelector(`#main [data-a=lang][data-v="${v}"]`).focus();
  },
  tab: (v) => {
    if (S.sheet) return;
    if (S.tab === "edit") { cancel(); if (v === "sites") return; }
    S.tab = v; hideNotice(); draw(true); poll();
  },
  clear: () => { S.url = ""; S.once = null; S.msg = ""; draw(); $("url").focus(); },
  once: () => { S.before = S.once && { ...S.once }; S.once ??= { ...match(S.url), auth: "" }; openSheet("once"); },
  decide,
  reset: () => { S.once = null; closeSheet(); draw(); },
  cancel: () => cancel(),
  back: () => cancel(),
  sheet: (v) => openSheet(v),
  send: () => submit(async (body) => {
    S.watch = (await api("POST", "/download", { ...body, async: true })).id;
    await loadJobs().catch(() => {});
    if (!S.sheet) notice(t("受け付けました。"), see());
  }),
  later: () => submit(async (body) => {
    await api("POST", "/schedule", body);
    await loadLater().catch(() => {});
    notice(t("後で実行に入れました。"), see());
  }),
  runLater: (v) => run(async () => {
    await api("POST", "/download/scheduled", { count: v === "all" ? "all" : Number(v), async: true });
    closeSheet();
    await Promise.all([loadJobs(), loadLater()]);
    draw(); notice(t("受け付けました。"));
  }),
  filter: (v) => { S.filter = v; drawLive(); },
  retry: (v) => retry(v ? [v] : retryable().map((j) => j.id)),
  erase: (v) => { erase(v); $("notice").querySelector("button").focus(); },
  undo: () => {
    S.erased.delete(S.erasing); S.erasing = "";
    hideNotice(); showJobs(); drawLive();
  },
  wipe,
  edit: (v) => openEdit(v ? draftOf(siteOf(v)) : newSite()),
  resume: () => { const [edit, orig] = S.left; S.orig = orig; openEdit(edit); },
  quick: (v) => {
    const o = target(), panel = S.sheet ? "#panel" : "#main";
    const [, part, set] = QUICK[v];
    // 入れるときは、同時に使わないものを先に外す
    if (set && !has(o.options, part)) for (const [, other, s] of QUICK) if (s === set && has(o.options, other)) o.options = flip(o.options, other);
    // 規定の形式のまま音声だけにすると、映像まで取得してしまうため外す
    if (part === AUDIO && !has(o.options, part) && has(o.options, S.initial.options)) o.options = flip(o.options, S.initial.options);
    o.options = flip(o.options, part); draw();
    document.querySelector(`${panel} [data-a=quick][data-v="${v}"]`).focus();
  },
  save: saveSite,
  remove: removeSite,
  login: (v) => startLogin(v),
  loginFor: (v) => { const j = S.jobs.find((x) => x.id === v); if (j) startLogin(j.auth_profile || "", j.url); },
  needLogin: () => { closeSheet(); draw(); startLogin(S.need.name, S.need.url); },
  startFirst: () => {
    const url = $("f-start").value.trim();
    if (!hostOf(url)) { notice(t("http:// か https:// で始まる URL を入れてください。")); return; }
    closeSheet(); draw(); openBrowser(S.need.name, url);
  },
};
$("app").addEventListener("click", (e) => {
  const b = e.target.closest("[data-a]");
  if (b) ACTIONS[b.dataset.a](b.dataset.v);
  else if (e.target.id === "shade") cancel();
});
$("app").addEventListener("input", (e) => {
  const input = e.target, k = input.dataset.k;
  if (input.id === "url") {
    S.url = input.value.trim(); S.once = null; S.msg = "";
    $("line").innerHTML = siteLine(); $("msg").hidden = true; $("clear").hidden = !input.value;
  } else if (k) {
    target()[k] = input.type === "checkbox" ? input.checked : input.value;
    if (k === "options") for (const b of input.closest("#panel, #main").querySelectorAll("[data-a=quick]")) b.setAttribute("aria-checked", has(input.value, QUICK[b.dataset.v][1]));
  }
});
// 読めなかったサムネイルは、壊れた印を出さずに隠す
$("app").addEventListener("error", (e) => { if (e.target.matches("img.thumb")) e.target.hidden = true; }, true);
addEventListener("keydown", (e) => {
  if (S.running || e.isComposing) return;
  if (e.key === "Escape" && S.sheet) cancel();
  if (e.key === "Enter" && e.target.id === "url") ACTIONS.send();
});

const wide = matchMedia("(min-width: 800px)");  // style.css でタブを左に縦に並べる幅
/** 隣のタブへ移るスワイプ。step は 1 なら右隣、-1 なら左隣。 */
function toTab(step) {
  const from = S.tab, to = TABS[TABS.findIndex(([k]) => k === from) + step]?.[0], main = $("main"), size = main.offsetWidth;
  return to && { dir: step > 0 ? "left" : "right", els: [main], size, need: Math.min(240, size / 3),
    onStart: () => { main.classList.add("drag"); drawUnder(to); },
    onEnd: () => { main.classList.remove("drag"); drawUnder(); },
    done: () => { if (S.tab === from) ACTIONS.tab(to); } };  // 動いている間に、別の画面が開いていることがある
}
const swiping = swipe($("app"), (hit) => {
  const panel = hit.closest("#panel");
  if (panel) {
    // 内容をスクロールしている途中では閉じない。上端のつまみからは、いつでも閉じられる
    if (!hit.closest(".grab") && (panel.scrollTop > 0 || hit.closest("textarea")?.scrollTop > 0)) return [];
    return [{ dir: "down", els: [panel], size: panel.offsetHeight, need: Math.min(160, panel.offsetHeight / 3),
      onMove: (r) => { $("shade").style.background = r ? `rgb(0 0 0 / ${0.5 * (1 - r)})` : ""; } }];
  }
  if (S.sheet || !hit.closest("#main, #foot")) return [];
  const size = $("main").offsetWidth;
  if (S.tab === "edit") return [{ dir: "right", els: [$("main"), $("foot")], size, need: Math.min(240, size / 3) }];
  const row = hit.closest(".erasable");
  // 行を消すスワイプを、タブの切り替えより優先する
  return [row && { dir: "left", els: [row], size: row.offsetWidth, need: row.offsetWidth / 3,
    onMove: (r) => { if (r) row.parentElement.classList.add("open"); }, done: () => erase(row.dataset.id) },
  ...(wide.matches || !S.sites ? [] : [toTab(1), toTab(-1)])].filter(Boolean);
});

// ---- 開始 ----
async function begin() {
  const q = new URLSearchParams(location.search), name = q.get("profile") || "", url = q.get("start_url") || "";
  draw();
  try { await Promise.all([loadSettings(), loadJobs().catch(() => {}), loadLater().catch(() => {})]); }
  catch (e) { S.error = e.message; draw(); return; }
  draw();
  // api の login_url から開いた場合: 該当するサイトを開くだけで、押すまでブラウザは開かない
  if (name || url) {
    history.replaceState({ depth: 0 }, "", location.pathname);
    S.startUrl = hostOf(url) ? url : "";
    if (siteOf(name)) { openEdit(draftOf(siteOf(name))); notice(t("「ログインする」か「ログインし直す」を押してください。")); }
    else startLogin(name, S.startUrl);
  }
  await login.init({
    label: (n) => t(siteOf(n)?.label || n),
    running: (on) => { S.running = on; hideNotice(); draw(); },
    ended: (text) => notice(text),
    saved: async (r) => {
      S.startUrl = "";
      notice(t("ログインを保存しました（cookie {0} 件）。", r.saved));
      try {
        await Promise.all([loadSettings(), loadJobs()]);
        if (S.edit && S.edit.name === r.profile) Object.assign(S.edit, { login: siteOf(r.profile).login, start_url: siteOf(r.profile).start_url });
        // このログインを待っていたものを、もう一度実行する
        const ids = S.jobs.filter((j) => j.status === "failed" && j.error_code === "login_required"
          && (j.auth_profile || match(j.url)?.name) === r.profile).map((j) => j.id);
        if (ids.length) { await api("POST", "/download/retry", { ids }); await loadJobs(); }
      } catch (e) { tell(e); }
      draw();
    },
  });
  setInterval(poll, POLL);
  document.addEventListener("visibilitychange", poll);
  // 閉じたアプリは再び動くとは限らないため、隠れるときに削除を確定する
  document.addEventListener("visibilitychange", () => { if (document.hidden && S.erasing) hideNotice(); });
  addEventListener("pagehide", settle);
}
begin();
