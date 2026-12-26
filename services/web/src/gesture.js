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
 * find(target) は、触れた場所で動かせるものの候補を配列で返す。無ければ空の配列。
 * 動き始めの向きに合うものを 1 つ選ぶ。同じ向きが 2 つあれば、先のものを選ぶ。
 *   { dir: 動かす向き(down・right・left), els: 動かす要素, size: 要素の大きさ, need: 払ったとみなす距離,
 *     onStart(): 動き始めたとき, onMove(割合), onEnd(): 元の位置に戻したとき,
 *     done(): 払い終わったときの処理。無ければ 1 つ前へ戻る }
 * 戻り値は、指が触れているか動いている途中かを返す関数。
 */
export function swipe(root, find) {
  let g = null;
  const down = () => g.dir === "down", sign = () => (g.dir === "left" ? -1 : 1);
  /** 指の動きを、候補の向きに沿った量と、それに直交する量に分ける。 */
  const along = (dir, dx, dy) => (dir === "down" ? [dy, dx] : [dir === "left" ? -dx : dx, dy]);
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
    // 動かしている行が描き直しで消えていたら、払ったことにしない
    const ok = !aborted && g.els[0].isConnected && (g.d >= g.need || (g.d >= FLICK && fast)), top = layers.at(-1);
    g.ending = true;
    move(ok ? g.size : 0, 200);
    setTimeout(() => {
      const { done, onEnd } = g;
      move(0, 0); g = null;
      onEnd?.();
      if (ok && done) done();
      else if (ok && top && layers.at(-1) === top) cancel();  // 動いている間に、戻る操作で閉じていることがある
    }, still.matches ? 0 : 210);
  };
  const release = (e) => {
    e.currentTarget.removeEventListener("touchend", release);
    e.currentTarget.removeEventListener("touchcancel", release);
    end(e.timeStamp, e.type === "touchcancel");
  };
  root.addEventListener("touchstart", (e) => {
    if (g?.ending) return;
    if (e.touches.length > 1) { end(e.timeStamp, true); return; }
    // 入力中の欄では、文字の選択やカーソルの移動を優先する
    if (e.target === document.activeElement && e.target.matches("input, textarea")) return;
    const found = find(e.target), t = e.touches[0];
    if (!found.length) { g = null; return; }
    g = { found, x: t.clientX, y: t.clientY, on: false, d: 0, log: [] };
    // 触れた要素が描き直しで消えると、離したことは root に届かない。消えても届く、その要素で受け取る
    e.target.addEventListener("touchend", release);
    e.target.addEventListener("touchcancel", release);
  }, { passive: true });
  root.addEventListener("touchmove", (e) => {
    if (!g || g.ending) return;
    const t = e.touches[0], dx = t.clientX - g.x, dy = t.clientY - g.y;
    if (!g.on) {
      if (Math.hypot(dx, dy) < START) return;
      const hit = g.found.find((f) => { const [a, b] = along(f.dir, dx, dy); return a > 0 && a >= Math.abs(b) * 1.3; });
      if (!hit) { g = null; return; }  // 別の向きの動きは、スクロールに任せる
      Object.assign(g, hit, { on: true });
      document.activeElement?.blur(); g.onStart?.();
    }
    if (e.cancelable) e.preventDefault();
    g.d = Math.max(0, along(g.dir, dx, dy)[0]);
    g.log = [...g.log, [e.timeStamp, g.d]].filter(([time]) => e.timeStamp - time < 100);
    move(g.d, 0);
  }, { passive: false });
  return () => Boolean(g);
}
