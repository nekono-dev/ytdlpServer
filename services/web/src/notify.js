// この端末の通知 (Web Push)。使えるかの判定、有効・無効、受け取る種類の保存。
import { api } from "./api.js";
import { lang } from "./i18n.js";

const CHOICES = "notify-choices";
const ios = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const installed = () => navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;

/** 通知を使える開き方か。iPhone は、ホーム画面に追加したアプリだけ。 */
export const supported = isSecureContext && "serviceWorker" in navigator && "PushManager" in window
  && "Notification" in window && (!ios || installed());

export const state = { on: false, completed: true, failed: true, relogin: true };
export const denied = () => supported && Notification.permission === "denied";

let key = null;  // サーバの公開鍵。押してから取りに行くと、許可の確認を出せない端末があるため、先に読む
const loadKey = async () => (key ??= bytes((await api("GET", "/push/key")).key));
const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const current = async () => (await navigator.serviceWorker.getRegistration())?.pushManager.getSubscription();
const sameKey = (sub) => new Uint8Array(sub.options.applicationServerKey ?? []).join() === key.join();
const register = (sub) => api("POST", "/push/subscriptions",
  { ...sub.toJSON(), lang, completed: state.completed, failed: state.failed, relogin: state.relogin });
async function subscribe() {
  await navigator.serviceWorker.register("sw.js");
  const { pushManager } = await navigator.serviceWorker.ready;
  return pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
}

/** 今の状態を読み、有効ならサーバへ登録し直す(サーバの登録が消えた場合と、言語を変えた場合のため)。 */
export async function sync() {
  if (!supported) return;
  try { Object.assign(state, JSON.parse(localStorage.getItem(CHOICES) || "{}")); } catch { /* 規定のまま */ }
  await loadKey();
  let sub = Notification.permission === "granted" ? await current() : null;
  if (sub && !sameKey(sub)) { await sub.unsubscribe(); sub = await subscribe(); }  // サーバの鍵が作り直された
  state.on = Boolean(sub);
  if (sub) await register(sub);
}
export async function enable() {
  if (await Notification.requestPermission() !== "granted") return;
  await loadKey();
  const sub = await subscribe();
  await register(sub);
  state.on = true;
}
export async function disable() {
  const sub = await current();
  if (sub) {
    await api("DELETE", "/push/subscriptions", { endpoint: sub.endpoint });
    await sub.unsubscribe();
  }
  state.on = false;
}
/** 受け取る種類を切り替える。kind は completed・failed・relogin。 */
export async function choose(kind) {
  state[kind] = !state[kind];
  try {
    const sub = await current();
    if (sub) await register(sub);
  } catch (e) { state[kind] = !state[kind]; throw e; }
  try { localStorage.setItem(CHOICES, JSON.stringify({ completed: state.completed, failed: state.failed, relogin: state.relogin })); } catch { /* この画面を開いている間だけ効く */ }
}
