// 開いた欄や画面を、スワイプとブラウザの戻る操作で 1 つ前へ戻す。

// ---- 戻る操作: 開くたびに履歴へ積む。戻ると、最後に開いたものの cancel を呼ぶ ----
// iPhone のホーム画面から開いたときは積まない。履歴があると、画面の端からの右スワイプに iOS の「戻る」も
// 同時に反応し、画面が二重に動く(止める方法は無い)。この開き方には戻るボタンが無いので、履歴は要らない
const useHistory = !navigator.standalone;
const layers = [];
let ready = Promise.resolve(), closed = null;

export function open(cancel) {
  layers.push(cancel);
  if (!useHistory) return;
  const depth = layers.length;
  ready = ready.then(() => history.pushState({ depth }, ""));
}
/** cancel を呼ばずに、n 個閉じる(決定・保存したとき)。 */
export function close(n = 1) {
  const count = layers.splice(-n).length;
  // history.go は遅れて効く。終わる前に次の画面を積むと、そちらが閉じてしまう
  if (count && useHistory) ready = ready.then(() => new Promise((done) => { closed = done; history.go(-count); }));
}
/** 取り消して 1 つ閉じる。 */
export function cancel() {
  const run = layers.at(-1);
  close(1);
  run?.();
}
addEventListener("popstate", (e) => {
  if (closed) { closed(); closed = null; return; }
  const depth = e.state?.depth || 0;
  while (layers.length > depth) layers.pop()();
  if (depth > layers.length) history.go(layers.length - depth);  // 進む操作では開き直さない
});
history.replaceState({ depth: 0 }, "");

// ---- スワイプ ----
const still = matchMedia("(prefers-reduced-motion: reduce)");
const START = 10, FLICK = 60, SPEED = 0.4;  // 動き始め(px)、払ったとみなす距離(px)と速さ(px/ms)

/**
 * find(target) は、触れた場所で動かせるものを返す。無ければ null。
 *   { dir: 動かす向き(down・right・left), els: 動かす要素, size: 要素の大きさ, need: 払ったとみなす距離,
 *     onMove(割合), done(): 払い終わったときの処理。無ければ 1 つ前へ戻る }
 * 戻り値は、指が触れているか動いている途中かを返す関数。
 */
export function swipe(root, find) {
  let g = null;
  const down = () => g.dir === "down", sign = () => (g.dir === "left" ? -1 : 1);
  const move = (d, ms) => {
    for (const e of g.els) {
      e.style.transition = ms && !still.matches ? `transform ${ms}ms ease-out` : "none";
      e.style.transform = d ? `translate${down() ? "Y" : "X"}(${d * sign()}px)` : "";
    }
    g.onMove?.(Math.min(1, d / g.size));
  };
  const end = (time, aborted) => {
    if (!g || g.ending) return;
    if (!g.on) { g = null; return; }
    // 速さは、離す直前 100ms の動きで測る
    const [t0, d0] = g.log[0], fast = time - g.log.at(-1)[0] < 80 && (g.d - d0) / Math.max(1, time - t0) > SPEED;
    const ok = !aborted && (g.d >= g.need || (g.d >= FLICK && fast)), top = layers.at(-1);
    g.ending = true;
    move(ok ? g.size : 0, 200);
    setTimeout(() => {
      const done = ok && g.done;
      move(0, 0); g = null;
      if (done) done();
      else if (ok && top && layers.at(-1) === top) cancel();  // 動いている間に、戻る操作で閉じていることがある
    }, still.matches ? 0 : 210);
  };
  root.addEventListener("touchstart", (e) => {
    if (g?.ending) return;
    if (e.touches.length > 1) { end(e.timeStamp, true); return; }
    // 入力中の欄では、文字の選択やカーソルの移動を優先する
    if (e.target === document.activeElement && e.target.matches("input, textarea")) return;
    const found = find(e.target), t = e.touches[0];
    g = found && { ...found, x: t.clientX, y: t.clientY, on: false, d: 0, log: [] };
  }, { passive: true });
  root.addEventListener("touchmove", (e) => {
    if (!g || g.ending) return;
    const t = e.touches[0], dx = t.clientX - g.x, dy = t.clientY - g.y, a = down() ? dy : dx * sign(), b = down() ? dx : dy;
    if (!g.on) {
      if (Math.hypot(dx, dy) < START) return;
      if (a <= 0 || a < Math.abs(b) * 1.3) { g = null; return; }  // 別の向きの動きは、スクロールに任せる
      g.on = true; document.activeElement?.blur();
    }
    if (e.cancelable) e.preventDefault();
    g.d = Math.max(0, a);
    g.log = [...g.log, [e.timeStamp, g.d]].filter(([time]) => e.timeStamp - time < 100);
    move(g.d, 0);
  }, { passive: false });
  root.addEventListener("touchend", (e) => end(e.timeStamp));
  root.addEventListener("touchcancel", (e) => end(e.timeStamp, true));
  // 触れている要素が描き直しで消えると、指を離したことが届かない。そのときは終わったとみなす
  return () => Boolean(g?.els[0].isConnected);
}
