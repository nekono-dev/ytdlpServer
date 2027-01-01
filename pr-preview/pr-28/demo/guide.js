// お試しページの帯。お試しであることを示し、画面の今の状態から、次に押すところを案内する。
(() => {
const T = (ja, en) => (document.documentElement.lang === "en" ? en : ja);
const $ = (id) => document.getElementById(id), find = (selector) => document.querySelector(selector);
const DUMMY = { c1: "demo@example.com", c2: "demo-password" };
function type(input, value) { input.value = value; input.dispatchEvent(new Event("input", { bubbles: true })); }
function sample(url) {
  if (!$("url")) find("#nav [data-v=add]")?.click();
  if ($("url")) type($("url"), url);
}
const ACTIONS = {
  video: () => sample(demoServer.videoUrl()),
  members: () => sample(demoServer.MEMBERS_URL),
  dummy: () => { for (const [id, value] of Object.entries(DUMMY)) if ($(id)) type($(id), value); },
};

/** ログイン中の案内。 */
function loginStep() {
  if (demoSite.loggedIn()) return { text: T("ログインできました。「保存」を押してください", "Logged in. Now press “Save”"), target: $("commit") };
  const field = demoSite.next(), shown = demoSite.visible(field), bar = $("bar");
  if (field === "go") {
    return { text: shown ? T("サイトの「ログイン」を押してください", "Press “Log in” on the site")
      : T("画面を上へ動かし、サイトの「ログイン」を押してください", "Scroll the site, then press its “Log in”") };
  }
  if ($("login")) {
    return { text: T("本物は入れず、ダミーの値を使ってください", "Use dummy values (never real ones)"), buttons: [["dummy", T("ダミーを入れる", "Fill in")]] };
  }
  if (!bar) return { text: T("貼り付けのボタンを押し、IDとパスワードの欄を開きます", "Press the paste button to open the ID and password card"), target: $("pbtn") };
  if (demoSite.focused() === field) {
    const target = bar.querySelector(`[data-s=${field}]`);
    return { text: T(`「${target.textContent}」を押してください`, `Press “${target.textContent}”`), target };
  }
  const name = field === "id" ? T("メールアドレス", "Email") : T("パスワード", "Password");
  return { text: shown ? T(`サイトの「${name}」の欄を押してください`, `Touch the “${name}” field on the site`)
    : T(`画面を上へ動かし、「${name}」の欄を押してください`, `Scroll the site and touch the “${name}” field`) };
}
/** 今の画面で次にすること: 文、押すところ、帯に出すボタン。 */
function step() {
  if (!$("run").hidden) return loginStep();
  const need = find("#panel [data-a=needLogin]");
  if (need) return { text: T("ログインが必要な動画でした。「ログインする」を押してください", "This video needs a login. Press “Log in”"), target: need };
  if ($("url")?.value && $("shade").hidden) return { text: T("「ダウンロード」を押してください", "Press “Download”"), target: find("#main [data-a=send]") };
  if (demoServer.usingLogin()) return { text: T("ログインを使って、動画を自動で取得しています", "Getting the video with your saved login") };
  return { text: T("見本", "Try a sample"), buttons: [["video", T("動画", "Video")], ["members", T("ログインが必要な動画", "Needs login")]] };
}

const bar = $("demo");
let html = "";
function show() {
  const { text, target, buttons = [] } = step();
  for (const e of document.querySelectorAll(".next")) if (e !== target) e.classList.remove("next");
  target?.classList.add("next");
  const now = `<div><p><b>${T("お試し版", "Demo")}</b>${T("・実際には保存されません", " · nothing is really saved")}</p><a href="../">${T("戻る", "Back")}</a></div>
<div><p class="step" role="status">${text}</p>${buttons.map(([k, label]) => `<button data-do="${k}">${label}</button>`).join("")}</div>`;
  if (now === html) return;  // 変わらなければ触らず、押している途中のボタンを消さない
  bar.innerHTML = html = now;
  demoSite.paint();  // サイトの中の印も、合わせて描き直す
}
bar.addEventListener("mousedown", (e) => e.preventDefault());  // 入力中の欄からカーソルを奪わない
bar.addEventListener("click", (e) => {
  const button = e.target.closest("[data-do]");
  if (button) { ACTIONS[button.dataset.do](); show(); }
});
show();
setInterval(show, 150);

// 見本の動画は実在しないため、一覧のリンクからは外のサイトを開かない
$("app").addEventListener("click", (e) => { if (e.target.closest("a.link")) e.preventDefault(); }, true);

// 本物の入力カードは、パスワード管理アプリに見つかるように作ってある。お試しでは、本物の値が入らないよう見つからない形に変える
new MutationObserver(() => {
  if ($("c2")?.type !== "password") return;
  $("c2").type = "text"; $("c2").className = "mask";
  for (const [id, value] of Object.entries(DUMMY)) {
    Object.assign($(id), { name: "demo-" + id, autocomplete: "off", placeholder: value });
    for (const mark of ["data-1p-ignore", "data-lpignore", "data-protonpass-ignore"]) $(id).setAttribute(mark, "true");
  }
}).observe($("sheet"), { childList: true });
})();
