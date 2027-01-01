// 操作画面: ダウンロード・状況・サイト・通知のタブと、サイトの編集、下から開く欄。
import { api } from "./api.js";
import * as login from "./login.js";
import * as notify from "./notify.js";
import { lang, setLang, t } from "./i18n.js";
import { cancel, close, open, swipe } from "./gesture.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const PATHS = {
  add: "M12 4v11M7 11l5 5 5-5M5 20h14", jobs: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  sites: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4", x: "M6 6l12 12M18 6L6 18", back: "M15 5l-7 7 7 7", next: "M9 6l6 6-6 6",
  redo: "M20 11a8 8 0 1 0-2.3 6M20 5v6h-6",
  notify: "M18 8a6 6 0 0 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M10 20a2 2 0 0 0 4 0",
};
const icon = (n, size = 24) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${PATHS[n]}"/></svg>`;

// 欄ごとの説明: 見出し、説明の文({0} には規定値が入る)、表。表は、分類ごとの [入る内容, したいこと] の並び
const HELP = {
  name: ["名前", "このサイトを見分ける名前です。英数字・-・_ で 64 文字まで。後から変えられません。", []],
  domains: ["対象のドメイン", "ここに書いたドメインの URL を送ると、この設定が使われます。example.com と書くと、www.example.com にも合います。", []],
  module: ["モジュール（JSON）", "サイトごとの処理（URL の書き換えと、オプションの追加）を JSON で書きます。空なら標準のモジュールを使います。止めるときは steps を空の [] にします。書き方は、使い方の文書にあります。", []],
  quick: ["オプション", "よく使う指定を、押すだけで入れたり外したりできます。下の「オプションを直接書く」の内容も一緒に変わります。", []],
  options: ["オプションを直接書く", "行を押すと入り、もう一度押すと外れます。空なら {0} を使います。", [
    ["画質と形式", [
      ["-S res:2160", "画質を 4K までにする"],
      ["-S res:1080", "画質を 1080p までにする"],
      ["-S res:720", "画質を 720p までにする"],
      ["-S res:480", "画質を 480p までにする"],
      ["-S vcodec:h264", "古い機器でも再生しやすい H.264 を選ぶ"],
      ["--merge-output-format mp4", "mp4 にまとめる（規定）"],
      ["--merge-output-format mkv", "mkv にまとめる"],
    ]],
    ["音声", [
      ["-x --audio-format mp3", "音声だけを mp3 で保存する"],
      ["-x --audio-format m4a", "音声だけを m4a で保存する"],
      ["-x --audio-format opus", "音声だけを opus で保存する"],
      ["--audio-quality 0", "音声を変換するとき、最も良い音質にする"],
      ["--format bv*+ba[language^=ja]/bv*+ba/best", "日本語の音声があれば選ぶ"],
    ]],
    ["字幕", [
      ["--write-subs --sub-langs ja", "日本語の字幕を保存する"],
      ["--write-subs --sub-langs ja,en", "日本語と英語の字幕を保存する"],
      ["--write-subs --sub-langs all", "すべての言語の字幕を保存する"],
      ["--write-auto-subs", "自動で作られた字幕も保存する"],
      ["--embed-subs", "字幕を動画に埋め込む"],
      ["--convert-subs srt", "字幕を srt に変換する"],
    ]],
    ["画像と動画の情報", [
      ["--embed-thumbnail", "サムネイルを埋め込む"],
      ["--write-thumbnail", "サムネイルを画像として保存する"],
      ["--embed-metadata", "題名や投稿者などを埋め込む"],
      ["--embed-chapters", "チャプターを埋め込む"],
      ["--write-description", "説明文をファイルに保存する"],
      ["--write-info-json", "動画の情報を JSON で保存する"],
    ]],
    ["保存する範囲", [
      ["--yes-playlist", "プレイリスト全体を保存する"],
      ["-I 1:10", "プレイリストの先頭 10 本だけ保存する"],
      ["--download-sections *0:00-1:00", "最初の 1 分だけ保存する"],
    ]],
    ["YouTube", [
      ["--extractor-args youtube:lang=ja", "題名などを日本語の翻訳にする"],
      ["--sponsorblock-remove sponsor", "動画内の宣伝を取り除く"],
      ["--sponsorblock-mark all", "宣伝や導入の部分に印を付ける"],
    ]],
    ["ファイルと通信", [
      ["--force-overwrites", "同じファイルを上書きする"],
      ["--windows-filenames", "Windows で使えない文字を避ける"],
      ["--limit-rate 5M", "通信の速さを抑える"],
      ["-N 4", "分割された動画を 4 つずつ同時に取得する"],
      ["--retries 30", "失敗したときの再試行を 30 回にする"],
      ["--sleep-requests 1", "アクセスの間隔を 1 秒あける"],
    ]],
  ]],
  savedir: ["保存先のフォルダ", "保存先の中に作るフォルダの名前です。空なら、保存先の直下に保存します。1 段だけで、/ は _ に置き換わります。", []],
  namefield: ["ファイル名", "行を押すと入り、もう一度押すと外れます。題名と ID のほかは、サイトやプレイリストによっては情報が無く、失敗することがあります。", [
    ["入れるもの", [
      ["%(title)s", "題名"],
      ["%(id)s", "動画の ID"],
      ["%(uploader)s", "投稿者"],
      ["%(channel)s", "チャンネル"],
      ["%(upload_date)s", "投稿日（20261226 の形）"],
      ["%(resolution)s", "映像の大きさ（1920x1080 の形）"],
      ["%(duration_string)s", "長さ（: は _ になる）"],
      ["%(extractor_key)s", "サイトの種類（Youtube など）"],
    ]],
  ]],
};
/** 欄の表の行を、分類を外して並べたもの。 */
const picksOf = (k) => HELP[k][2].flatMap(([, rows]) => rows);

const DEFAULT = "*";  // 「その他のサイト」を表す、画面の中だけの名前(プロファイル名には使えない文字)
const POLL = 3000;
const AUDIO = "-x --audio-format m4a";
const QUICK = [["音声だけ保存する", AUDIO], ["日本語字幕も保存する", "--write-subs --sub-langs ja"], ["サムネイルを埋め込む", "--embed-thumbnail"]];
/** 規定値を、オプションごとに分けたもの。 */
const basics = () => S.initial.options.split(/ (?=--)/);
// サーバが自動で付けるオプションのうち、取得の結果に関わるもの。空の欄に薄く示すだけで、送らない
const AUTO = ["--no-playlist", "--extractor-args youtube:player_client=default,mweb", "--extractor-args youtubepot-bgutilhttp:…", "--js-runtimes node"];
const STATUS = { probing: ["解析中", "sub"], queued: ["待機中", "sub"], in_progress: ["実行中", ""], completed: ["完了", "done"] };
const FILTERS = [["all", "すべて"], ["busy", "進行中"], ["failed", "失敗"], ["completed", "完了"]];
const KEYS = ["name", "domains", "options", "savedir", "namefield", "module"];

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
  redo: null,     // もう一度ダウンロードするかを確かめている、完了の記録 { id, title }
  history: null,  // 通知の履歴。読み込む前は null
  relogin: null,  // サイトごとのセッション更新の通知設定。読み込む前は null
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
  const rest = [...QUICK.map(([, v]) => v), ...basics()].reduce((s, v) => (has(s, v) ? flip(s, v) : s), o.options).trim();
  return [...names, rest && t("追加のオプションあり"), o.savedir ? t("保存先 {0}", o.savedir) : t("保存先の直下")].filter(Boolean).join(SEP());
}
const loginText = (s) => s.relogin_required ? `<span class="err">${t("再ログインが必要")}</span>`
  : s.login === "valid" ? `<span class="done">${t("ログイン済み")}</span>`
    : s.login === "expired" ? `<span class="err">${t("ログイン切れ")}</span>` : t("ログインなし");
/** 欄に出すモジュール。1 つの処理を 1 行にまとめる。無ければ空。 */
const showModule = (m) => (m ? `{\n  "version": ${m.version},\n  "steps": [${m.steps.map((s) => "\n    " + JSON.stringify(s)).join(",")}${m.steps.length ? "\n  " : ""}]\n}` : "");
/** 欄のモジュールを、送る形(UTF-8 の JSON を base64 にしたもの)にする。空か標準のままなら空で、サーバは標準のものを使う。 */
function packModule(o) {
  const text = o.module.trim();
  return !text || text === showModule(o.standard_module) ? "" : btoa(Array.from(new TextEncoder().encode(text), (b) => String.fromCharCode(b)).join(""));
}
/** 編集用の写し。ドメインは 1 行の文字にする。 */
const draftOf = (s) => ({ ...s, domains: s.domains.join(", ") });
const dirty = () => S.edit && KEYS.some((k) => S.edit[k] !== S.orig[k]);

// ---- 表示 ----
function time(sec) {
  if (!sec) return "";
  const d = new Date(sec * 1000), hm = d.getHours() + ":" + String(d.getMinutes()).padStart(2, "0");
  return d.toDateString() === new Date().toDateString() ? hm : `${d.getMonth() + 1}/${d.getDate()} ${hm}`;
}
/** 取得した量や速さ。分からなければ空。 */
function bytes(n) {
  if (n === null || n === undefined) return "";
  const [unit, size] = [["GB", 1e9], ["MB", 1e6], ["KB", 1e3]].find(([, s]) => n >= s) ?? ["KB", 1e3];
  const v = n / size;
  return `${v < 10 ? v.toFixed(1) : Math.round(v)} ${unit}`;
}
/** 秒数を 分:秒 (1 時間以上は 時:分:秒) にする。 */
function span(sec) {
  const two = (n) => String(n).padStart(2, "0"), h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60;
  return (h ? `${h}:${two(m)}` : m) + ":" + two(sec % 60);
}
const STAGES = { video: "映像を取得中", audio: "音声を取得中", download: "取得中", merge: "映像と音声を結合中", finish: "仕上げ中" };
/** 実行中の行の下に出す、進み具合のバーと文。分からない値は出さない。 */
function progressBar(p) {
  const stage = STAGES[p?.stage] ? p.stage : "download", percent = p?.percent ?? null;
  const fetching = stage !== "merge" && stage !== "finish", speed = fetching && p?.speed ? bytes(p.speed) + "/s" : "";
  const rest = !fetching ? [] : percent === null ? [bytes(p?.downloaded), speed]
    : [speed, (p.eta ?? null) !== null && t("残り {0}", span(p.eta))];
  // 100% になるまでは 100 と出さない
  const left = t(STAGES[stage]) + (percent === null ? "" : ` ${Math.floor(percent)}%`);
  return `<div class="prog"><div class="track${percent === null ? " unknown" : ""}" role="progressbar" aria-label="${esc(t(STAGES[stage]))}" aria-valuemin="0" aria-valuemax="100"${percent === null ? "" : ` aria-valuenow="${Math.floor(percent)}"`}><i${percent === null ? "" : ` style="width:${percent}%"`}></i></div><div class="info"><span>${esc(left)}</span><span>${esc(rest.filter(Boolean).join(SEP()))}</span></div></div>`;
}
/** 描き直すたびに、動き続けるバーが最初に戻らないよう、時刻に合わせた位置から動かす。 */
const syncBars = () => { for (const e of document.querySelectorAll(".prog .unknown i")) e.style.animationDelay = `-${Math.round(performance.now() % 1600)}ms`; };
/** もう一度実行できる記録。ログインを待っている失敗は、ログインしてから実行する。 */
const redoable = (j) => j.status === "completed" || (j.status === "failed" && j.error_code !== "login_required");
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
  if (j.status === "in_progress") return main(" running", progressBar(j.progress));
  if (group(j) === "busy") return main("", "");
  // 左へスワイプすると、後ろの「消す」が、右へは「再実行」が見える。ボタンは、スワイプできないときのためのもの
  const button = (cls, a, label, name) => `<button class="${cls}" data-a="${a}" data-v="${esc(j.id)}" aria-label="${esc(t(label, j.title || j.url))}">${icon(name, 20)}</button>`;
  const again = j.status === "completed" ? button("again", "redo", "{0} をもう一度ダウンロードする", "redo") : "";
  const front = redoable(j) ? `<span class="front" aria-hidden="true">${icon("redo", 22)}${t("再実行")}</span>` : "";
  return `<div class="slot"><span class="behind" aria-hidden="true">${t("消す")}</span>${front}${main(` erasable${redoable(j) ? " redoable" : ""}`, again + button("erase", "erase", "{0} の記録を消す", "x"))}</div>`;
}
const group = (j) => (j.status === "failed" || j.status === "completed" ? j.status : "busy");
const countOf = (k) => { const c = S.counts, busy = (c.probing || 0) + (c.queued || 0) + (c.in_progress || 0);
  return k === "busy" ? busy : k === "all" ? busy + (c.failed || 0) + (c.completed || 0) : c[k] || 0; };
const retryable = () => S.jobs.filter((j) => j.status === "failed" && j.error_code !== "login_required");
const listBox = (rows) => rows.length ? `<div class="list">${rows.map(jobRow).join("")}</div>` : `<p class="sub">${t("ありません。")}</p>`;

// ---- 通知 ----
/** 通知の履歴の時刻。1 時間以内は分、今日は時間、昨日とそれより前は日時で示す。 */
function ago(at) {
  const d = new Date(at * 1000), now = new Date(), minutes = Math.floor((now - d) / 60000);
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86400000);
  if (minutes < 1) return t("たった今");
  if (minutes < 60) return t("{0} 分前", minutes);
  if (days === 0) return t("{0} 時間前", Math.floor(minutes / 60));
  return days === 1 ? t("昨日 {0}", `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`) : time(at);
}
const RESULTS = { completed: "ダウンロードが完了しました", failed: "ダウンロードに失敗しました", login: "ログインが必要です", relogin: "セッションを更新してください" };
function notifySwitches() {
  const row = (v, on, label, sub = "") => `<button class="row" role="switch" aria-checked="${on}" data-a="notify" data-v="${v}"><span>${t(label)}${sub && `<span class="sub">${t(sub)}</span>`}</span><span class="sw"></span></button>`;
  const { on, completed, failed, relogin } = notify.state;
  return `<div class="list">${row("on", on, "この端末に通知する", notify.denied() ? "端末の設定で、このアプリの通知を許可してください" : "ダウンロードの結果を知らせます")}${on ? row("completed", completed, "完了したとき") + row("failed", failed, "失敗したとき") + row("relogin", relogin, "セッション更新の時期") : ""}</div>`;
}
function historyList() {
  const items = S.history;
  const body = !items ? `<p class="sub">${t("読み込んでいます…")}</p>`
    : !items.length ? `<p class="sub">${t("お知らせはまだありません。")}</p>`
      : `<div class="list">${items.map((h) => `<button class="row" data-a="${h.profile ? "edit" : "tab"}" data-v="${esc(h.profile || "jobs")}"><span><b class="${h.kind === "completed" ? "" : "err"}">${t(RESULTS[h.kind] ?? h.kind)}</b><span class="sub">${esc(h.title)}</span><span class="sub">${esc(ago(h.at))}</span></span></button>`).join("")}</div>
<p class="sub history-end">${t("履歴は {0} 日で消えます。", 30)}</p>`;
  return `<p class="sub history-head">${t("お知らせの履歴")}</p>${body}`;
}

/** サイトごとのセッション更新の通知設定。何日前と時刻は、変えたらすぐに保存する。 */
function reloginList() {
  const items = S.relogin;
  if (!items) return "";
  const days = (v) => [1, 2, 3, 4, 5, 6, 7].map((d) => `<option value="${d}" ${v === d ? "selected" : ""}>${t("{0} 日前", d)}</option>`).join("");
  const row = (s) => `<div class="row"><span><b>${esc(t(s.label))}</b><span class="sub">${t("セッション更新の通知")}</span></span><button class="swbtn" role="switch" aria-checked="${s.enabled}" aria-label="${esc(t("{0} のセッション更新の通知", t(s.label)))}" data-a="reloginOn" data-v="${esc(s.name)}"><span class="sw"></span></button></div>
${s.enabled ? `<div class="row relogin-when"><label>${t("知らせる時期")}<select data-r="days_before" data-v="${esc(s.name)}" aria-label="${esc(t("{0} を何日前に知らせるか", t(s.label)))}">${days(s.days_before)}</select></label><label>${t("時刻")}<input type="time" data-r="time" data-v="${esc(s.name)}" value="${esc(s.time)}" aria-label="${esc(t("{0} を知らせる時刻", t(s.label)))}"></label></div>` : ""}`;
  return `<p class="sub history-head">${t("サイトごとのセッション更新の通知")}</p><div class="list">${items.map(row).join("")}</div>`;
}

// 3 秒ごとに変わる部分。ここだけを差し替え、入力中の欄とスクロールの位置を保つ
const LIVE = {
  recent: () => `<h2>${t("最近")}</h2>${listBox(S.jobs.slice(0, 3))}`,
  status: () => `<div class="seg" role="group" aria-label="${t("絞り込み")}">${FILTERS.map(([k, l]) =>
    `<button data-a="filter" data-v="${k}" aria-pressed="${S.filter === k}">${t(l)} ${countOf(k)}</button>`).join("")}</div>
${listBox(S.jobs.filter((j) => S.filter === "all" || group(j) === S.filter))}
${["all", "failed"].includes(S.filter) && retryable().length ? `<button class="full" data-a="retry" data-v="">${t("失敗をすべて再試行")}</button>` : ""}
${["all", "completed"].includes(S.filter) && countOf("completed") ? `<button class="full" data-a="sheet" data-v="wipe">${t("完了をすべて消す")}</button>` : ""}
${notify.supported ? "" : `<div class="list guide"><a class="row" href="setup.html"><span>${t("通知を受け取るには")}<span class="sub">${t("SSL とホーム画面への追加が必要です。手順を見る")}</span></span>${icon("next", 20)}</a></div>`}
<p class="sub">${t("記録は {0} 日で消えます。保存した動画は消えません。", Math.max(1, Math.round(S.ttl / 86400)))}</p>`,
  waiting: () => S.later.length ? `<button class="row card" data-a="sheet" data-v="later"><span><b>${t("後で実行 {0} 件", S.later.length)}</b><span class="sub">${t("まとめてダウンロードします")}</span></span>${icon("next", 20)}</button>` : "",
  switches: notifySwitches,
  relogin: reloginList,
  history: historyList,
};
const live = (k) => `<div data-live="${k}">${LIVE[k]()}</div>`;

const quickList = (o) => `<div class="list">${QUICK.map(([l, v], i) => `<button class="row" role="switch" aria-checked="${has(o.options, v)}" data-a="quick" data-v="${i}"><span>${t(l)}</span><span class="sw"></span></button>`).join("")}</div>`;
const autoText = () => [t("自動で付くオプション:"), S.initial.options, ...AUTO, t("--cookies（ログインを保存したサイト）")].join("\n");
// サイトの設定と「今回だけ変える」で、同じ欄を使う
const ask = (k) => `<button class="ask" data-a="help" data-v="${k}" aria-controls="help" aria-expanded="${S.help === k}" aria-label="${esc(t("{0} の説明", t(HELP[k][0])))}"><i aria-hidden="true">?</i></button>`;
const cap = (k, text) => `<div class="cap"><label for="f-${k}">${t(text)}</label>${ask(k)}</div>`;
const fields = (o) => `<div class="cap"><h2>${t("オプション")}</h2>${ask("quick")}</div>${quickList(o)}
${cap("options", "オプションを直接書く")}<textarea id="f-options" rows="9" data-k="options" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${autoText()}">${esc(o.options)}</textarea>
${cap("savedir", "保存先のフォルダ")}<input id="f-savedir" data-k="savedir" autocomplete="off" value="${esc(o.savedir)}" placeholder="${t("空なら保存先の直下")}">
${cap("namefield", "ファイル名")}<input id="f-namefield" data-k="namefield" autocomplete="off" autocapitalize="off" spellcheck="false" value="${esc(o.namefield)}" placeholder="${esc(t("空なら {0}", S.initial.namefield))}">
${cap("module", "モジュール（JSON）")}<textarea id="f-module" rows="9" data-k="module" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${t("空なら標準のモジュール")}">${esc(o.module)}</textarea>
${o.standard_module ? `<button class="full" data-a="standard">${t("標準のモジュールに戻す")}</button>` : ""}`;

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
  notify: () => `<h1>${t("通知")}</h1>${live("switches")}${live("relogin")}${live("history")}`,
  edit: () => {
    const e = S.edit, isDefault = e.name === DEFAULT;
    const top = isDefault ? `<p class="sub">${t("どのサイトにも合わない URL で使います。")}</p>`
      : e.isNew ? `${cap("name", "名前（英数字・-・_）")}<input id="f-name" data-k="name" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${t("例: example")}" value="${esc(e.name)}">`
        : `<div class="list"><div class="row"><div><b>${t("ログイン")}</b><span class="sub">${loginText(e)}</span></div><button class="act ${e.login === "expired" || e.relogin_required ? "go" : ""}" data-a="login" data-v="${esc(e.name)}">${t(e.login === "missing" ? "ログインする" : "ログインし直す")}</button></div></div>`;
    return `<div class="head"><button data-a="back" aria-label="${t("サイトの一覧へ戻る")}">${icon("back")}</button><h1>${e.isNew ? t("サイトを追加") : esc(labelOf(e))}</h1></div>
${top}${isDefault ? "" : `${cap("domains", "対象のドメイン（複数なら「,」で区切る）")}<input id="f-domains" data-k="domains" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${t("例: example.com")}" value="${esc(e.domains)}">`}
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

/** 完了の記録を実行し直す前の確認。画面の中央に重ねる。 */
function drawConfirm() {
  const job = !S.running && S.redo;
  $("confirm").hidden = !job;
  $("main").inert = $("nav").inert = Boolean(job);
  $("confirm").innerHTML = job ? `<div class="dlg" role="alertdialog" aria-modal="true" aria-labelledby="dlg-title" aria-describedby="dlg-text" tabindex="-1"><h1 id="dlg-title">${t("もう一度ダウンロードしますか？")}</h1><p class="name">${esc(job.title)}</p><p class="sub" id="dlg-text">${t("ダウンロード先に同じファイルがある場合は上書きされます。")}</p><div class="btns"><button data-a="cancel">${t("やめる")}</button><button class="go" data-a="redoNow">${t("再実行する")}</button></div></div>` : "";
}
function askRedo(id) {
  const j = S.jobs.find((x) => x.id === id);
  if (!j || S.redo || S.sheet) return;
  const from = document.activeElement?.dataset.a === "redo" && id;
  closeHelp(); hideNotice();
  S.redo = { id, title: j.title || j.url };
  drawConfirm();
  $("confirm").firstElementChild.focus();
  open(() => {
    S.redo = null; drawConfirm();
    if (from) document.querySelector(`#main [data-a=redo][data-v="${CSS.escape(from)}"]`)?.focus();
  });
}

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
  // 説明している欄が画面から消えたら、説明も閉じる
  if (S.help && !document.querySelector(`${S.sheet ? "#panel" : "#main"} [data-a=help][data-v="${S.help}"]`)) closeHelp();
  drawConfirm();
  syncBars();
  drawNav();
}
/** スワイプしたときに後ろに見える、移る先の画面を描く。省略時は、編集の画面の後ろの一覧か、無し。 */
function drawUnder(tab = S.tab === "edit" ? "sites" : "") {
  const under = $("under");
  under.hidden = !tab;
  under.innerHTML = tab && !S.running ? VIEWS[tab]() : "";
  for (const e of under.querySelectorAll("[id]")) e.removeAttribute("id");  // 前の画面と同じ id を 2 つ置かない
}
const TABS = [["add", "ダウンロード"], ["jobs", "状況"], ["sites", "サイト"], ...(notify.supported ? [["notify", "通知"]] : [])];
function drawNav() {
  const failed = S.counts.failed || 0, current = S.tab === "edit" ? "sites" : S.tab;
  $("nav").classList.toggle("four", TABS.length === 4);
  $("nav").innerHTML = TABS.map(([k, l]) =>
    `<button data-a="tab" data-v="${k}" ${current === k ? 'aria-current="page"' : ""}>${icon(k)}${t(l)}${k === "jobs" && failed ? `<i aria-label="${t("失敗 {0} 件", failed)}">${failed}</i>` : ""}</button>`).join("");
}
const shown = new WeakMap();
function drawLive() {
  if (!swiping()) for (const e of document.querySelectorAll("#main [data-live]")) {  // 動かしている行を途中で消さない
    const html = LIVE[e.dataset.live]();
    if (shown.get(e) !== html) { e.innerHTML = html; shown.set(e, html); }  // 変わらなければ触らず、押している途中のボタンを消さない
  }
  syncBars();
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
  S.sites = [...sites, { ...d, name: DEFAULT, label: "その他のサイト", domains: [], login: "", preset: true }].map((s) => ({ ...s, module: showModule(s.module) }));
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
  if (sent?.error_code === "login_required" && !S.sheet && !S.redo && !S.running && S.tab !== "edit") {
    S.need = { name: sent.auth_profile || "", url: sent.url };
    openSheet("need");
  }
}
const loadLater = async () => { S.later = await api("GET", "/schedule"); };
const loadHistory = async () => { S.history = (await api("GET", "/push/history")).items; };
const loadRelogin = async () => { S.relogin = (await api("GET", "/push/relogin-settings")).sites; };
let polling = false;
async function poll() {
  if (polling || document.hidden || S.running || !S.sites) return;
  polling = true;
  try {
    await loadJobs();
    if (S.tab === "jobs" && !S.sheet) await loadLater();
    if (S.tab === "notify") await Promise.all([loadHistory(), loadRelogin()]);
    drawLive();
  }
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
/** 欄の説明を出す。開いたまま、下の欄に入力できる。もう一度押すか × で閉じる。 */
function openHelp(k) {
  if (S.help === k) { closeHelp(); return; }
  const [title, text, list] = HELP[k];
  let n = 0;
  hideNotice();
  $("help").setAttribute("aria-label", t("{0} の説明", t(title)));
  $("help").innerHTML = `<div class="top"><b>${t(title)}</b><button data-a="closeHelp" aria-label="${t("閉じる")}">${icon("x", 20)}</button></div>
<p>${esc(t(text)).replace("{0}", () => `<code>${esc(S.initial[k])}</code>`)}</p>
${list.length ? `<div class="picks">${list.map(([group, rows], g) => `<h3><span>${t(group)}</span>${g ? "" : `<span>${t("入る内容")}</span>`}</h3>${rows.map(([part, want]) =>
    `<button class="pick" data-a="pick" data-v="${n++}" title="${esc(part)}"><i aria-hidden="true"></i><span>${t(want)}</span><code>${esc(part)}</code></button>`).join("")}`).join("")}</div>` : ""}`;
  $("help").hidden = false; S.help = k; $("app").classList.add("helping");
  markHelp(); markPicks(); room();
  // 説明している欄を、枠に隠れない位置へ動かす
  document.querySelector(`${S.sheet ? "#panel" : "#main"} [data-a=help][data-v="${k}"]`).closest(".cap").scrollIntoView({ block: "start" });
}
function closeHelp() {
  if (!S.help) return;
  const back = $("help").contains(document.activeElement) && document.querySelector(`${S.sheet ? "#panel" : "#main"} [data-a=help][data-v="${S.help}"]`);
  $("help").hidden = true; S.help = ""; $("app").classList.remove("helping");
  markHelp(); back?.focus?.();
}
const markHelp = () => { $("panel").setAttribute("aria-modal", !S.help);  // 開いている間は、枠も読み上げの対象にする
  for (const b of document.querySelectorAll(".ask")) b.setAttribute("aria-expanded", b.dataset.v === S.help); };
/** 枠の高さを画面に伝え、その分だけ下の画面を縮める。iPhone ではキーボードが画面に重なるため、その高さも伝える。 */
function room() {
  if (!S.help) return;
  const v = window.visualViewport, keys = v ? Math.round(innerHeight - v.height - v.offsetTop) : 0;
  $("app").style.setProperty("--keys", (keys > 100 ? keys : 0) + "px");
  $("app").style.setProperty("--help", $("help").offsetHeight + "px");
}
addEventListener("resize", room);
window.visualViewport?.addEventListener("resize", room);
window.visualViewport?.addEventListener("scroll", room);
/** オプションの並びを、名前と値の組に分ける。 */
const groups = (options) => options.trim().split(/\s+(?=--?[a-z])/i).filter(Boolean);
const LONG = { "-f": "--format", "-S": "--format-sort", "-x": "--extract-audio", "-I": "--playlist-items", "-N": "--concurrent-fragments", "-r": "--limit-rate", "-R": "--retries" };
/** 同じものかを比べるための名前。並べ替え(-S)は重ねて効くので、項目ごとに分ける。 */
function nameOf(group) {
  const [short, value = ""] = group.split(/[\s=]+/), name = LONG[short] ?? short;
  return name === "--format-sort" ? `${name} ${value.split(":")[0]}` : name;
}
/** 実際に使われるオプション。空の欄には規定値が使われる。 */
const inUse = (options) => options.trim() || S.initial.options;
/** オプションを入れる。同じ名前の指定は、新しいものに置き換える。区切りの空白は 1 つにそろえる。 */
function addOption(options, part) {
  const names = groups(part).map(nameOf);
  // 規定値のまま音声だけにすると、映像まで取得してしまうため外す
  const drop = names.includes("--extract-audio") ? basics() : [];
  return [...groups(inUse(options)).filter((g) => !names.includes(nameOf(g)) && !drop.includes(g)), part].join(" ");
}
/** ファイル名の部品を、カーソルの位置(入力中でなければ末尾)に入れる。前後が詰まるときだけ空白を足す。 */
function addName(input, part) {
  const at = document.activeElement === input ? [input.selectionStart, input.selectionEnd] : [input.value.length, input.value.length];
  const left = input.value.slice(0, at[0]), right = input.value.slice(at[1]);
  return [left + (/[^\s([{「『【_-]$/.test(left) ? " " : "") + part, (/^[^\s)\]}」』】_.-]/.test(right) ? " " : "") + right];
}
/** ファイル名の部品を外す。残った空のかっこと、余った空白も除く。 */
const cutName = (value, part) => value.split(part).join("").replace(/\(\s*\)|\[\s*\]|【\s*】|「\s*」/g, "").replace(/\s+/g, " ").trim();
function pick(i) {
  const k = S.help, part = picksOf(k)[i][0], o = target(), input = $("f-" + k);
  let caret = -1;
  if (k === "options") o[k] = has(inUse(o[k]), part) ? flip(inUse(o[k]), part) : addOption(o[k], part);
  else if (o[k].includes(part)) o[k] = cutName(o[k], part);
  else { const [head, tail] = addName(input, part); o[k] = head + tail; caret = head.length; }
  input.value = o[k];
  if (document.activeElement === input) input.setSelectionRange(...(caret < 0 ? [o[k].length, o[k].length] : [caret, caret]));
  markPicks(); markQuick();
}
/** 欄に入っている行へ印を付ける。 */
function markPicks() {
  const o = target(), k = S.help;
  for (const b of $("help").querySelectorAll("button.pick")) {
    const part = picksOf(k)[b.dataset.v][0];
    b.setAttribute("aria-pressed", k === "options" ? has(inUse(o[k]), part) : o[k].includes(part));
  }
}
const markQuick = () => { for (const b of document.querySelectorAll(`${S.sheet ? "#panel" : "#main"} [data-a=quick]`)) b.setAttribute("aria-checked", has(target().options, QUICK[b.dataset.v][1])); };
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
const newSite = (name = "", domain = "") => ({ isNew: true, name, label: name, domains: domain, ...S.initial, module: "", login: "missing", preset: false });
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
  const body = { options: o.options.trim(), savedir: o.savedir.trim(), namefield: o.namefield.trim(), module: packModule(o) };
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
  const module = packModule(o);
  if (module) body.module = module;
  if (S.once?.auth) body.auth_profile = S.once.auth;
  return body;
}
function submit(send) {
  S.msg = "";
  const work = run(async () => { await send(request()); S.url = ""; S.once = null; }, (e) => { S.msg = e.message; if (e.expired) tell(e); });
  draw();
  return work.then(() => draw());
}
const retry = (ids, done = "再試行します。") => run(async () => { await api("POST", "/download/retry", { ids }); await loadJobs(); drawLive(); if (done) notice(t(done)); });

// ---- 操作 ----
const target = () => (S.sheet === "once" ? S.once : S.edit);
const ACTIONS = {
  reload: () => location.reload(),
  lang: (v) => {
    setLang(v); S.msg = ""; hideNotice(); draw();
    notify.sync().catch(() => {});  // 通知の文の言語も変える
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
  help: openHelp,
  closeHelp,
  pick,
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
  notify: (v) => run(async () => {
    try {
      if (v !== "on") await notify.choose(v);
      else if (notify.state.on) await notify.disable();
      else await notify.enable();
    } finally {
      drawLive();
      document.querySelector(`#main [data-a=notify][data-v="${v}"]`)?.focus();
    }
  // 信頼されていない証明書の SSL などでは、登録そのものができない
  }, (e) => (e.expired || e.status ? tell(e) : notice(t("通知を有効にできませんでした。SSL の証明書が信頼されていないと使えません。"), undefined, 8))),
  reloginOn: (v) => {
    const s = S.relogin.find((x) => x.name === v);
    if (!s) return;
    api("PUT", "/push/relogin-settings/" + encodeURIComponent(v),
      { enabled: !s.enabled, days_before: s.days_before, time: s.time })
      .then((saved) => { Object.assign(s, saved); drawLive(); }).catch(tell);
  },
  retry: (v) => retry(v ? [v] : retryable().map((j) => j.id)),
  redo: askRedo,
  redoNow: () => {
    const id = S.redo?.id;
    if (!id || S.busy) return;  // ほかの操作の結果を待っている間は、欄を開いたままにする
    cancel();
    retry([id], "");
  },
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
    const part = QUICK[v][1];
    o.options = has(o.options, part) ? flip(o.options, part) : addOption(o.options, part); draw();
    if (S.help) markPicks();
    document.querySelector(`${panel} [data-a=quick][data-v="${v}"]`).focus();
  },
  standard: () => { const o = target(); o.module = $("f-module").value = showModule(o.standard_module); },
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
  else if (e.target.id === "shade" || e.target.id === "confirm") cancel();
});
// 行を押しても、入力中の欄からカーソルとキーボードを奪わない
$("help").addEventListener("mousedown", (e) => { if (e.target.closest(".pick")) e.preventDefault(); });
$("app").addEventListener("change", (e) => {
  const input = e.target, k = input.dataset.r;
  if (!k) return;
  const s = S.relogin?.find((x) => x.name === input.dataset.v);
  if (!s) return;
  const next = { enabled: s.enabled, days_before: s.days_before, time: s.time, [k]: k === "days_before" ? Number(input.value) : input.value };
  api("PUT", "/push/relogin-settings/" + encodeURIComponent(s.name), next)
    .then((saved) => { Object.assign(s, saved); drawLive(); }).catch(tell);
});
$("app").addEventListener("input", (e) => {
  const input = e.target, k = input.dataset.k;
  if (input.id === "url") {
    S.url = input.value.trim(); S.once = null; S.msg = "";
    $("line").innerHTML = siteLine(); $("msg").hidden = true; $("clear").hidden = !input.value;
  } else if (k) {
    target()[k] = input.type === "checkbox" ? input.checked : input.value;
    if (k === "options") markQuick();
    if (S.help) markPicks();
  }
});
// 読めなかったサムネイルは、壊れた印を出さずに隠す
$("app").addEventListener("error", (e) => { if (e.target.matches("img.thumb")) e.target.hidden = true; }, true);
addEventListener("keydown", (e) => {
  if (S.running || e.isComposing) return;
  if (e.key === "Escape") { if (S.help) closeHelp(); else if (S.sheet || S.redo) cancel(); }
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
  if (S.sheet || S.redo || !hit.closest("#main, #foot")) return [];
  const size = $("main").offsetWidth;
  if (S.tab === "edit") return [{ dir: "right", els: [$("main"), $("foot"), $("help")], size, need: Math.min(240, size / 3) }];
  const row = hit.closest(".erasable");
  // 行を消すスワイプと再実行のスワイプを、タブの切り替えより優先する
  const slide = (dir, mark, done) => ({ dir, els: [row], size: row.offsetWidth, need: row.offsetWidth / 3,
    onMove: (r) => { if (r) row.parentElement.classList.add(mark); },
    onEnd: () => row.parentElement.classList.remove(mark), done });
  const rerun = () => {
    const j = S.jobs.find((x) => x.id === row.dataset.id);
    if (j?.status === "completed") askRedo(j.id);
    else if (j && redoable(j)) retry([j.id], "再実行します。");
  };
  return [row && slide("left", "open", () => erase(row.dataset.id)),
    row?.classList.contains("redoable") && slide("right", "redo", rerun),
  ...(wide.matches || !S.sites ? [] : [toTab(1), toTab(-1)])].filter(Boolean);
});

// ---- 開始 ----
async function begin() {
  const q = new URLSearchParams(location.search), name = q.get("profile") || "", url = q.get("start_url") || "";
  draw();
  try { await Promise.all([loadSettings(), loadJobs().catch(() => {}), loadLater().catch(() => {})]); }
  catch (e) { S.error = e.message; draw(); return; }
  // 通知を押して開いた場合は、状況を表示する
  if (q.get("tab") === "jobs") { S.tab = "jobs"; history.replaceState({ depth: 0 }, "", location.pathname); }
  draw();
  notify.sync().then(drawLive, () => {});
  navigator.serviceWorker?.addEventListener("message", (e) => {
    if (!e.data?.open || S.running || S.sheet || S.redo) return;
    const q = new URLSearchParams(String(e.data.open).split("?")[1] || "");
    const name = q.get("profile") || "";
    if (name && siteOf(name)) { if (S.tab === "edit") cancel(); openEdit(draftOf(siteOf(name))); }
    else if (S.tab !== "edit") ACTIONS.tab("jobs");
  });
  navigator.serviceWorker?.startMessages();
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
        if (S.edit && S.edit.name === r.profile) Object.assign(S.edit, { login: siteOf(r.profile).login, relogin_required: siteOf(r.profile).relogin_required, start_url: siteOf(r.profile).start_url });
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
