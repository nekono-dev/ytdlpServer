// 画面の言語。コードには日本語の文を書き、英語のときだけ en.js の対訳に置き換える。
import en from "./en.js";

const KEY = "lang", EN = new Map(Object.entries(en));
/** 選んだ言語があればそれを、無ければブラウザの言語(Accept-Language と同じ順)を使う。どちらも無ければ英語。 */
function preferred() {
  let saved = null;
  try { saved = localStorage.getItem(KEY); } catch { /* 保存を禁じた設定では、毎回ブラウザの言語に従う */ }
  if (saved === "ja" || saved === "en") return saved;
  return (navigator.languages ?? [navigator.language]).map((l) => l.slice(0, 2).toLowerCase()).find((l) => l === "ja" || l === "en") ?? "en";
}
export let lang = preferred();

/** 今の言語の文。{0} などは args に置き換える。対訳の無い文(サイト名や yt-dlp の出力)は、そのまま返す。 */
export const t = (text, ...args) => ((lang === "en" && EN.get(text)) || text).replace(/\{(\d)\}/g, (all, i) => args[i] ?? all);

/** 描き直さない部分(index.html とログイン中のボタン)を、今の言語にする。元の日本語は data-label・data-text に置いてある。 */
export function apply() {
  document.documentElement.lang = lang;
  for (const e of document.querySelectorAll("[data-label]")) {
    e.setAttribute("aria-label", t(e.dataset.label));
    if (e.matches("button")) e.title = t(e.dataset.label);  // 絵だけのボタンの説明
  }
  for (const e of document.querySelectorAll("[data-text]")) e.textContent = t(e.dataset.text);
}
export function setLang(next) {
  lang = next;
  try { localStorage.setItem(KEY, next); } catch { /* この画面を開いている間だけ効く */ }
  apply();
}
apply();
