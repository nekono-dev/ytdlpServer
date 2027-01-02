// 操作画面 (services/web/src/app.js・gesture.js)。
import { type APIRequestContext, expect, type Page, test } from "@playwright/test"

type State = { requests: Record<string, unknown>[]; schedule: { url: string }[]; sites: Record<string, Record<string, unknown>>; default: Record<string, string> }

// サイトの設定の規定値
const FORMAT = "--format bv*+ba/best --merge-output-format mp4", NAME = "%(title)s [%(id)s]"

const state = async (request: APIRequestContext): Promise<State> => (await request.get("/test/state")).json()
const setState = (request: APIRequestContext, data: object) => request.post("/test/state", { data })
const act = (page: Page, a: string, v?: string) => page.locator(`[data-a="${a}"]${v === undefined ? "" : `[data-v="${v}"]`}:visible`).last()
const tab = (page: Page, v: string) => page.locator(`#nav [data-v="${v}"]`).click()
const edit = async (page: Page, name: string) => { await tab(page, "sites"); await page.locator(`#main [data-a="edit"][data-v="${name}"]`).click() }
const session = async (request: APIRequestContext) => (await (await request.get("/login/session")).json()).state

test.use({ viewport: { width: 390, height: 760 }, hasTouch: true, isMobile: true })
test.beforeEach(async ({ page, request }) => {
  await request.delete("/login/session")
  await request.post("/login/test/config", { data: {} })
  await setState(request, {})
  page.on("pageerror", (e) => { throw e })
})

/** 指の動きを、通信の遅れに左右されない速さで起こす。払った速さは時刻から測られるため、処理が遅れても step どおりの時刻を付ける。 */
const swipe = async (page: Page, selector: string, dx: number, dy: number, step = 40) => {
  // 見つけてから触れるまでに描き直されると、画面から消えた要素に触れ、何も起こらない。そのときは見つけ直す
  while (!await page.locator(selector).first().evaluate(async (e, [dx, dy, step]) => {
    if (!e.isConnected) return false
    const r = e.getBoundingClientRect(), x = r.left + Math.min(r.width / 2, 60), y = r.top + Math.min(r.height / 2, 60)
    const began = performance.now()
    const fire = (type: string, i: number) => {
      const t = new Touch({ identifier: 1, target: e, clientX: x + (dx * i) / 8, clientY: y + (dy * i) / 8 })
      const event = new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === "touchend" ? [] : [t], changedTouches: [t] })
      Object.defineProperty(event, "timeStamp", { value: began + step * (type === "touchend" ? i + 1 : i) })
      e.dispatchEvent(event)
    }
    fire("touchstart", 0)
    for (let i = 1; i <= 8; i++) { await new Promise((f) => setTimeout(f, step)); fire("touchmove", i) }
    await new Promise((f) => setTimeout(f, step)); fire("touchend", 8)
    await new Promise((f) => setTimeout(f, 350))
    return true
  }, [dx, dy, step]));
}

const wait = (ms: number) => new Promise((f) => setTimeout(f, ms))
/** タブを開く。開いた直後の描き直しで、触れている行が消えないよう、読み終わるのを待つ。 */
const show = async (page: Page, v: string) => {
  await Promise.all([page.waitForResponse("**/jobs"), tab(page, v)])
  await wait(100)
}

test.describe("送信", () => {
  test("合うサイトの設定を示し、その内容で送る", async ({ page, request }) => {
    await page.goto("/")
    await page.locator("#url").fill("https://www.youtube.com/watch?v=a")
    await expect(page.locator("#line")).toContainText("YouTube の設定")
    await act(page, "send").click()
    await expect(page.locator("#notice")).toContainText("受け付けました")
    await expect(page.locator("#url")).toHaveValue("")
    await expect(page.locator("#main .row").first()).toContainText("解析中")
    expect((await state(request)).requests).toEqual([
      { url: "https://www.youtube.com/watch?v=a", options: "-f bv*+ba/best --merge-output-format mp4", savedir: "youtube", namefield: NAME, async: true }])
  })

  test("ドメインの一致だけで選び、長いドメインを優先する", async ({ page, request }) => {
    const s = (await state(request)).sites
    const site = (name: string, domain: string) => ({ ...s.x, name, label: name, domains: [domain] })
    await setState(request, { sites: { ...s, short: site("short", "example.com"), long: site("long", "video.example.com") } })
    await page.goto("/")
    for (const [url, label] of [["https://netflix.com/", "その他のサイト"], ["https://m.x.com/a", "X (Twitter)"],
      ["https://a.video.example.com/", "long"], ["https://example.com/", "short"]]) {
      await page.locator("#url").fill(url)
      await expect(page.locator("#line b")).toHaveText(`${label} の設定`)
    }
  })

  test("URL でない入力は送らず、理由を示す", async ({ page, request }) => {
    await page.goto("/")
    await act(page, "send").click()
    await expect(page.locator("#msg")).toContainText("URL を入れて")
    await page.locator("#url").fill("ftp://example.com/a")
    await act(page, "send").click()
    await expect(page.locator("#msg")).toContainText("http://")
    expect((await state(request)).requests).toEqual([])
  })

  test("今回だけの変更を送り、サイトの設定は変えない", async ({ page, request }) => {
    const before = (await state(request)).sites.youtube
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    await page.locator("#panel [data-a=quick]").nth(0).click()
    await page.locator("#f-savedir").fill("audio")
    await page.locator("#f-auth").selectOption("niconico")
    await act(page, "decide").click()
    await expect(page.locator("#line")).toContainText("今回だけ変更")
    await act(page, "send").click()
    await expect(page.locator("#notice")).toContainText("受け付けました")
    const s = await state(request)
    expect(s.requests[0]).toMatchObject({ savedir: "audio", auth_profile: "niconico", options: "-f bv*+ba/best -x --audio-format m4a" })
    expect(s.sites.youtube).toEqual(before)
  })

  test("チェックを付けて決定すると、サイトの設定にも保存する", async ({ page, request }) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    await expect(page.locator("#f-keep")).not.toBeChecked()
    await page.locator("#f-savedir").fill("audio")
    await page.locator("#f-auth").selectOption("niconico")
    await page.getByLabel("YouTube の設定にも反映する").check()
    // 切り替えを押して描き直しても、チェックは残る
    await page.locator("#panel [data-a=quick]").nth(0).click()
    await expect(page.locator("#f-keep")).toBeChecked()
    // 断られたら、欄を開いたまま理由を示す
    const options = await page.locator("#f-options").inputValue()
    await page.locator("#f-options").fill("--exec ls")
    await act(page, "decide").click()
    await expect(page.locator("#notice")).toHaveText("--exec は使えません。")
    expect(await page.locator("#notice").evaluate((e) => {
      const r = e.getBoundingClientRect()
      return e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))
    }), "暗い幕の裏に隠れない").toBe(true)
    await expect(page.locator("#f-options")).toHaveValue("--exec ls")
    await page.locator("#f-options").fill(options)
    await act(page, "decide").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    await expect(page.locator("#shade")).toBeHidden()
    await expect(page.locator("#line")).toContainText("保存先 audio")
    const saved = (await state(request)).sites.youtube
    expect(saved).toMatchObject({ savedir: "audio", options, domains: expect.arrayContaining(["youtu.be"]) })
    expect(saved).not.toHaveProperty("auth")
    expect(saved).not.toHaveProperty("keep")
    // 使うログインだけは今回の分として残る
    await act(page, "send").click()
    await expect(page.locator("#notice")).toContainText("受け付けました")
    expect((await state(request)).requests[0]).toMatchObject({ savedir: "audio", auth_profile: "niconico" })
    // どのサイトにも合わない URL では「その他のサイト」に保存し、今回だけの変更は残さない
    await page.locator("#url").fill("https://example.com/a")
    await act(page, "once").click()
    await page.locator("#f-savedir").fill("misc")
    await page.getByLabel("その他のサイト の設定にも反映する").check()
    await act(page, "decide").click()
    await expect(page.locator("#line")).toContainText("保存先 misc")
    await expect(page.locator("#line")).not.toContainText("今回だけ変更")
    expect((await state(request)).default).toMatchObject({ options: "--windows-filenames", savedir: "misc", namefield: NAME })
  })

  test("断られたら理由を示し、入力を残す", async ({ page }) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    await page.locator("#f-options").fill("--exec ls")
    await act(page, "decide").click()
    await act(page, "send").click()
    await expect(page.locator("#msg")).toHaveText("--exec は使えません。")
    await expect(page.locator("#url")).toHaveValue("https://youtu.be/a")
    await expect(page.locator("#line")).toContainText("今回だけ変更")
  })

  test("後で実行に入れ、先頭の 1 件と残りを実行する", async ({ page, request }) => {
    await page.goto("/")
    for (const url of ["https://youtu.be/1", "https://youtu.be/2", "https://youtu.be/3"]) {
      await page.locator("#url").fill(url)
      await act(page, "later").click()
      await expect(page.locator("#url")).toHaveValue("")
    }
    await tab(page, "jobs")
    await act(page, "sheet", "later").click()
    await act(page, "runLater", "1").click()
    await expect(page.locator("[data-live=waiting]")).toContainText("2 件")
    await act(page, "sheet", "later").click()
    await act(page, "runLater", "all").click()
    await expect(page.locator("[data-live=waiting] .row")).toHaveCount(0)
    await expect(page.locator("[data-live=status] .list .row")).toHaveCount(3)
    expect((await state(request)).requests).toEqual([{ count: 1, async: true }, { count: "all", async: true }])
  })
})

test.describe("状況", () => {
  const jobs = [
    { status: "in_progress", title: "実行中の動画", url: "https://youtu.be/1" },
    { status: "failed", title: "<b>失敗</b>した動画", url: "https://x.com/1", error: "ERROR: not found", failed_count: 5 },
    { status: "failed", title: "ログイン待ち", url: "https://www.nicovideo.jp/1", error_code: "login_required", auth_profile: "niconico" },
    { status: "completed", title: "完了した動画", url: "https://youtu.be/2", savedir: "<i>music" },
  ]

  test("理由と件数を示し、絞り込みと再試行ができる", async ({ page, request }) => {
    await setState(request, { jobs })
    await page.goto("/")
    await expect(page.locator("#nav i")).toHaveText("2")
    await tab(page, "jobs")
    const rows = page.locator("[data-live=status] .list .row")
    await expect(rows).toHaveCount(4)
    await expect(rows.nth(1)).toContainText("<b>失敗</b>した動画")
    await expect(rows.nth(1)).toContainText("ERROR: not found（5 回失敗）")
    await expect(rows.nth(2)).toContainText("ログインが必要です")
    await expect(rows.nth(3).locator(".sub")).toContainText("・保存先 <i>music")
    await expect(rows.nth(0).locator(".sub")).toContainText("・保存先の直下")
    // 元のページへのリンク。URL でないものは文字だけにする
    const link = rows.nth(0).locator("a")
    await expect(link).toHaveText("youtu.be/1")
    await expect(link).toHaveAttribute("href", "https://youtu.be/1")
    await expect(link).toHaveAttribute("target", "_blank")
    await expect(link).toHaveAttribute("rel", "noopener noreferrer")
    await setState(request, { jobs: [{ status: "failed", title: "", url: "javascript:alert(1)" }] })
    await expect(rows).toHaveCount(5, { timeout: 6000 })
    await expect(rows.nth(4)).toContainText("javascript:alert(1)")
    await expect(rows.nth(4).locator("a")).toHaveCount(0)
    await setState(request, {})
    await setState(request, { jobs })
    await expect(rows).toHaveCount(4, { timeout: 6000 })
    await act(page, "filter", "failed").click()
    await expect(rows).toHaveCount(2)
    await act(page, "retry", "").click()
    await expect(rows).toHaveCount(1)
    expect((await state(request)).requests).toEqual([{ retry: ["<b>失敗</b>した動画-1"] }])
  })

  test("サムネイルを出し、無いものと読めないものは文字だけにする", async ({ page, request }) => {
    await page.route("**/jobs/thumbnails/*", (route) => route.request().url().endsWith("ok.svg")
      ? route.fulfill({ contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="180"><rect width="320" height="180" fill="teal"/></svg>' })
      : route.fulfill({ status: 404 }))
    const [ok, lost] = ["ok.svg", "lost.jpg"].map((n) => "/jobs/thumbnails/" + n)
    await setState(request, { jobs: [{ ...jobs[0], title: "とても長い題名の動画".repeat(6), thumbnail: ok }, { ...jobs[1], thumbnail: lost }, jobs[3]] })
    await page.goto("/")
    await tab(page, "jobs")
    const rows = page.locator("[data-live=status] .list .row")
    await expect(rows.nth(0).locator("img")).toBeVisible()
    // 一覧は描き直されるため、要素をつかんだまま測らない
    await expect(rows.nth(0).locator("img")).toHaveCSS("width", "80px")
    await expect(rows.nth(0).locator("img")).toHaveCSS("height", "45px")
    await expect(rows.nth(1).locator("img")).toBeHidden()
    await expect(rows.nth(2).locator("img")).toHaveCount(0)
    for (const i of [0, 1, 2]) await expect(rows.nth(i).locator("a")).toBeVisible()
    expect(await page.locator("#main").evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0)
  })

  test("操作しなくても更新され、入力中の URL とカーソルは変わらない", async ({ page, request }) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/typing")
    await setState(request, { jobs })
    await expect(page.locator("#nav i")).toHaveText("2", { timeout: 6000 })
    await expect(page.locator("[data-live=recent]")).toContainText("実行中の動画")
    await expect(page.locator("#url")).toBeFocused()
    await expect(page.locator("#url")).toHaveValue("https://youtu.be/typing")
  })
})

test.describe("状況の再実行", () => {
  const jobs = [
    { status: "in_progress", title: "実行中", url: "https://youtu.be/1" },
    { status: "failed", title: "失敗", url: "https://x.com/1", error: "not found", failed_count: 5 },
    { status: "failed", title: "ログイン待ち", url: "https://www.nicovideo.jp/1", error_code: "login_required", auth_profile: "niconico" },
    { status: "completed", title: "完了した動画", url: "https://youtu.be/2" },
  ]
  const row = (title: string) => `[data-live=status] .row[data-id^="${title}"]`
  const dialog = (page: Page) => page.getByRole("alertdialog")
  const sent = async (request: APIRequestContext) => (await state(request)).requests
  const start = async (page: Page) => {
    await Promise.all([page.waitForResponse("**/login/session"), page.goto("/")])
    await show(page, "jobs")
  }
  test.beforeEach(async ({ page, request }) => {
    await setState(request, { jobs })
    await start(page)
  })

  test("失敗の行を右へ払うと、確認せずに再実行する", async ({ page, request }) => {
    await swipe(page, row("失敗"), 200, 0)
    await expect(page.locator("#notice")).toHaveText("再実行します。")
    await expect(dialog(page)).toBeHidden()
    await expect(page.locator("#main h1")).toHaveText("状況")
    await expect(page.locator(row("失敗"))).toContainText("待機中")
    expect(await sent(request)).toEqual([{ retry: ["失敗-1"] }])
  })

  test("完了の行を右へ払うと確認し、「再実行する」で待機中になる", async ({ page, request }) => {
    await swipe(page, row("完了した動画"), 200, 0)
    await expect(dialog(page)).toContainText("もう一度ダウンロードしますか？")
    await expect(dialog(page)).toContainText("完了した動画")
    await expect(dialog(page)).toContainText("ダウンロード先に同じファイルがある場合は上書きされます。")
    expect(await page.locator(row("完了した動画")).evaluate((e: HTMLElement) => e.style.transform)).toBe("")
    await expect(page.locator("#main h1")).toHaveText("状況")
    expect(await sent(request)).toEqual([])
    // 開いている間は、払っても何も起こらない
    await swipe(page, "#confirm h1", -200, 0)
    await expect(dialog(page)).toBeVisible()
    await page.getByRole("button", { name: "再実行する" }).click()
    await expect(dialog(page)).toBeHidden()
    await expect(page.locator(row("完了した動画"))).toContainText("待機中")
    expect(await sent(request)).toEqual([{ retry: ["完了した動画-3"] }])
  })

  test("やめる・外側・Esc・戻る操作では、何もせずに閉じる", async ({ page, request }) => {
    for (const close of [
      () => page.getByRole("button", { name: "やめる" }).click(),
      () => page.locator("#confirm").click({ position: { x: 5, y: 5 } }),
      () => page.keyboard.press("Escape"),
      () => page.goBack(),
    ]) {
      await swipe(page, row("完了した動画"), 200, 0)
      await expect(dialog(page)).toBeVisible()
      await close()
      await expect(dialog(page)).toBeHidden()
    }
    await expect(page.locator(row("完了した動画"))).toContainText("完了")
    expect(await sent(request)).toEqual([])
    // 閉じた後は、タブと一覧を操作できる
    await tab(page, "sites")
    await expect(page.locator("#main h1")).toHaveText("サイト")
  })

  test("実行中とログイン待ちの行は、右へ払ってもタブが移るだけ", async ({ page, request }) => {
    for (const title of ["実行中", "ログイン待ち"]) {
      await swipe(page, row(title), 200, 0)
      await expect(page.locator("#main h1")).toHaveText("ダウンロード")
      await expect(dialog(page)).toBeHidden()
      await show(page, "jobs")
    }
    expect(await sent(request)).toEqual([])
  })

  test("引いている間は「再実行」を見せ、足りなければ戻る", async ({ page, request }) => {
    const front = page.locator(row("完了した動画")).locator("..").locator(".front")
    await expect(front).toBeHidden()
    const slow = swipe(page, row("完了した動画"), 55, 0, 300)
    await expect(front).toBeVisible()
    await expect(front).toHaveText("再実行")
    await slow
    await expect(front).toBeHidden()
    await expect(dialog(page)).toBeHidden()
    expect(await sent(request)).toEqual([])
  })
})

test.describe("状況の進み具合", () => {
  const running = (title: string, progress: object | null) => ({ status: "in_progress", title, url: "https://youtu.be/1", progress })
  const progress = (stage: string, percent: number | null, downloaded: number | null = null, speed: number | null = null, eta: number | null = null) =>
    ({ stage, percent, downloaded, speed, eta })

  test("段階ごとの文とバーを出し、次の更新で変わる", async ({ page, request }) => {
    await setState(request, { jobs: [
      running("映像", progress("video", 62.9, 1000, 8_400_000, 24)),
      running("合成", progress("merge", 45)),
      running("不明", progress("download", null, 154_000_000, 2_100_000)),
      running("仕上げ", progress("finish", null)),
      running("まだ", null),
    ] })
    await page.goto("/")
    await tab(page, "jobs")
    const info = (title: string) => page.locator(`[data-live=status] .row[data-id^="${title}"] .info span`)
    const bar = (title: string) => page.locator(`[data-live=status] .row[data-id^="${title}"] [role=progressbar]`)
    await expect(info("映像")).toHaveText(["映像を取得中 62%", "8.4 MB/s・残り 0:24"])
    await expect(bar("映像")).toHaveAttribute("aria-valuenow", "62")
    await expect(info("合成")).toHaveText(["映像と音声を結合中 45%", ""])
    await expect(info("不明")).toHaveText(["取得中", "154 MB・2.1 MB/s"])
    await expect(info("仕上げ")).toHaveText(["仕上げ中", ""])
    await expect(info("まだ")).toHaveText(["取得中", ""])
    for (const title of ["不明", "仕上げ", "まだ"]) await expect(bar(title)).toHaveClass(/unknown/)
    await expect(bar("映像")).not.toHaveClass(/unknown/)
    // 音声の取得に移ると、バーは 0 から進み直す
    await setState(request, {})
    await setState(request, { jobs: [running("映像", progress("audio", 3, 100, 900_000, 3725))] })
    await expect(info("映像")).toHaveText(["音声を取得中 3%", "900 KB/s・残り 1:02:05"], { timeout: 6000 })
  })
})

// 画面を試すブラウザは配信先につながらないので、端末の通知の部分だけを差し替える
const fakePush = (page: Page, answer = "granted") => page.addInitScript((answer) => {
  let sub: any = null, permission = "default"
  const pushManager = {
    getSubscription: async () => sub,
    subscribe: async (o: any) => (sub = {
      endpoint: "https://web.push.apple.com/x", options: o,
      toJSON: () => ({ endpoint: "https://web.push.apple.com/x", keys: { p256dh: "p", auth: "a" } }),
      unsubscribe: async () => { sub = null },
    }),
  }
  const reg = { pushManager }
  Object.defineProperty(window, "Notification", { value: {
    get permission() { return permission },
    requestPermission: async () => (permission = answer),
  } })
  Object.defineProperty(navigator, "serviceWorker", { value: {
    register: async () => reg, ready: Promise.resolve(reg), getRegistration: async () => reg,
    addEventListener: () => {}, startMessages: () => {},
  } })
}, answer)

test.describe("通知のタブ", () => {
  const sw = (page: Page, v: string) => page.locator(`#main [data-a=notify][data-v="${v}"]`)
  const sent = async (request: APIRequestContext) => ((await state(request)) as any).push

  test("有効にすると種類の切り替えが出て、選んだ内容で登録し直し、無効にすると消す", async ({ page, request }) => {
    await fakePush(page)
    await page.goto("/")
    await expect(page.locator("#nav button")).toHaveText(["ダウンロード", "状況", "サイト", "通知"])
    await tab(page, "notify")
    await expect(sw(page, "on")).toHaveAttribute("aria-checked", "false")
    await expect(sw(page, "completed")).toHaveCount(0)
    await sw(page, "on").click()
    await expect(sw(page, "on")).toHaveAttribute("aria-checked", "true")
    await expect(sw(page, "failed")).toHaveAttribute("aria-checked", "true")
    await sw(page, "completed").click()
    await expect(sw(page, "completed")).toHaveAttribute("aria-checked", "false")
    await expect.poll(async () => (await sent(request)).at(-1)).toMatchObject({ method: "POST", lang: "ja", completed: false, failed: true })
    await sw(page, "on").click()
    await expect(sw(page, "completed")).toHaveCount(0)
    await expect.poll(async () => (await sent(request)).at(-1)).toEqual({ method: "DELETE", endpoint: "https://web.push.apple.com/x" })
  })

  test("許可しないと、オフのままで理由を示し、登録しない", async ({ page, request }) => {
    await fakePush(page, "denied")
    await page.goto("/")
    await tab(page, "notify")
    await sw(page, "on").click()
    await expect(sw(page, "on")).toContainText("端末の設定で、このアプリの通知を許可してください")
    await expect(sw(page, "on")).toHaveAttribute("aria-checked", "false")
    expect(await sent(request)).toEqual([])
  })

  test("履歴を新しい順に出し、行を押すと一覧の画面を開く", async ({ page, request }) => {
    await fakePush(page)
    await page.goto("/")
    await tab(page, "notify")
    await expect(page.locator("#main")).toContainText("お知らせはまだありません。")
    await expect(page.locator("#main")).not.toContainText("30 日で消えます")
    const now = Date.now() / 1000
    await setState(request, { history: [{ kind: "failed", title: "録画", at: now - 30 }, { kind: "completed", title: "散歩", at: now - 300 }] })
    const rows = page.locator("#main [data-live=history] .row")
    await expect(rows).toHaveCount(2)
    await expect(rows.first()).toContainText("ダウンロードに失敗しました")
    await expect(rows.first()).toContainText("たった今")
    await expect(rows.last()).toContainText("5 分前")
    await expect(page.locator("#main")).toContainText("履歴は 30 日で消えます。")
    await rows.first().click()
    await expect(page.locator("#main h1")).toHaveText("状況")
  })

  test("サイトごとにセッション更新の通知を設定でき、履歴から開く", async ({ page, request }) => {
    await fakePush(page)
    await page.goto("/")
    await tab(page, "notify")
    const area = page.locator("#main [data-live=relogin]")
    await expect(area).toContainText("サイトごとのセッション更新の通知")
    const days = area.locator('select[data-v="youtube"]')
    await expect(days).toHaveValue("3")
    await days.selectOption("5")
    await expect.poll(async () => ((await state(request)) as any).relogin.youtube).toMatchObject({ days_before: 5, time: "09:00" })
    await area.locator('[data-a=reloginOn][data-v="youtube"]').click()
    await expect.poll(async () => ((await state(request)) as any).relogin.youtube.enabled).toBe(false)
    await expect(area.locator('select[data-v="youtube"]')).toHaveCount(0)
    const now = Date.now() / 1000
    await setState(request, { history: [{ kind: "relogin", title: "YouTube: 前回のログインから時間が経っています", at: now - 30, profile: "youtube" }] })
    const row = page.locator("#main [data-live=history] .row").first()
    await expect(row).toContainText("セッションを更新してください")
    await row.click()
    await expect(page.locator("#main h1")).toHaveText("YouTube")
  })

  test("通知を押して開いた場合は、一覧の画面から始まる", async ({ page }) => {
    await page.goto("/?tab=jobs")
    await expect(page.locator("#main h1")).toHaveText("状況")
    await expect(page).toHaveURL(/\/$/)
  })

  test("使えない開き方では、タブを出さず、手順への案内を出す", async ({ page }) => {
    await page.addInitScript(() => { delete (window as any).PushManager })
    await page.goto("/")
    await expect(page.locator("#nav button")).toHaveText(["ダウンロード", "状況", "サイト"])
    await tab(page, "jobs")
    await expect(page.locator('#main a[href="setup.html"]')).toContainText("通知を受け取るには")
  })
})

test.describe("通知の手順のページ", () => {
  const NETWORK = { address: "192.168.10.5", mask: "255.255.255.0", prefix: 24, gateway: "192.168.10.1", dns: "192.168.10.1", dhcp: true }
  const open = async (page: Page, request: APIRequestContext, setup: object) => {
    await setState(request, { setup })
    await page.goto("/setup.html")
    await expect(page.locator("#content")).toBeVisible()
  }
  const windows = (extra: object = {}) => ({ platform: "windows", ssl: true, ssl_url: "https://192.168.10.5:8443/", name: "DESKTOP-09", network: NETWORK, ...extra })
  const headings = (page: Page) => page.locator("h2:visible")

  test("Windows 版で SSL が有効なら、すべての手順を PC の値で示す", async ({ page, request }) => {
    await open(page, request, windows())
    await expect(headings(page)).toHaveCount(7)
    await expect(page.locator("dd")).toHaveText(["192.168.10.5", "255.255.255.0", "192.168.10.1", "192.168.10.1"])
    await expect(page.locator(".win b")).toHaveText(["192.168.10.5", "255.255.255.0", "192.168.10.1", "192.168.10.1"])
    await expect(page.locator("body")).toContainText("ytdlp Server (DESKTOP-09)")
    await expect(page.locator("a", { hasText: "証明書をダウンロード" })).toHaveAttribute("href", "setup/ca.crt")
    await expect(page.locator("a", { hasText: "SSL のページを開く" })).toHaveAttribute("href", "https://192.168.10.5:8443/")
  })

  for (const width of [320, 390, 640]) {
    test(`幅 ${width}px で、画像の欄の値が欄の中に収まる`, async ({ page, request }) => {
      await page.setViewportSize({ width, height: 760 })
      await open(page, request, windows({ network: { ...NETWORK, address: "192.168.100.200", gateway: "192.168.100.254", dns: "192.168.100.254" } }))
      const image = page.locator('img[src="windows-ip-edit.png"]')
      await image.scrollIntoViewIfNeeded()
      await expect.poll(() => image.evaluate((e: HTMLImageElement) => e.complete && e.naturalWidth > 0)).toBe(true)
      const frame = (await image.boundingBox())!
      for (const value of await page.locator(".win b").all()) {
        const box = (await value.boundingBox())!
        expect(box.x).toBeGreaterThan(frame.x)
        expect(box.x + box.width).toBeLessThan(frame.x + frame.width * 0.94)
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    })
  }

  test("固定済みなら、事前準備は 1 文だけにする", async ({ page, request }) => {
    await open(page, request, windows({ network: { ...NETWORK, dhcp: false } }))
    await expect(page.locator(".fixed")).toContainText("192.168.10.5）は、すでに固定されています")
    await expect(page.locator(".win")).toHaveCount(0)
  })

  test("取得できない値は、PC で確かめ方を示し、画像の欄は空にする", async ({ page, request }) => {
    await open(page, request, windows({ network: { ...NETWORK, gateway: null } }))
    await expect(page.locator("dd").nth(2)).toHaveText("PC で確認")
    await expect(page.locator('.win b[data-field="gateway"]')).toHaveText("")
    await expect(page.locator(".unknown")).toBeVisible()
  })

  test("SSL が無効の Windows 版では、有効にする方法だけを示す", async ({ page, request }) => {
    await open(page, request, { platform: "windows", ssl: false })
    await expect(headings(page)).toHaveText(["SSL を有効にしてください"])
  })

  test("SSL の無い Docker 版では、SSL への対応を案内する", async ({ page, request }) => {
    await open(page, request, { platform: "docker" })
    await expect(headings(page)).toHaveText(["SSL への対応が必要です"])
  })

  test("SSL の Docker 版では、ホーム画面への追加と通知の有効化だけを示す", async ({ page, request }) => {
    // 画面は HTTP で配るので、同じファイルを https の名前で開いたことにする
    await page.route("https://docker.test/**", async (route) => {
      const url = new URL(route.request().url())
      if (url.pathname === "/setup/info") return route.fulfill({ json: { platform: "docker" } })
      const r = await request.get(url.pathname)
      return route.fulfill({ status: r.status(), headers: r.headers(), body: await r.body() })
    })
    await page.goto("https://docker.test/setup.html")
    await expect(headings(page)).toHaveText(["1ホーム画面に追加する", "2通知を有効にする"])
    await expect(page.locator(".add")).toHaveText("共有ボタンから「ホーム画面に追加」を選びます。")
    await expect(page.locator("a", { hasText: "SSL のページを開く" })).toHaveCount(0)
  })
})

test.describe("記録の削除", () => {
  const jobs = [
    { status: "in_progress", title: "実行中", url: "https://youtu.be/1" },
    { status: "failed", title: "失敗/1", url: "https://x.com/1", error: "not found", failed_count: 5 },
    { status: "completed", title: "完了1", url: "https://youtu.be/2" },
    { status: "completed", title: "完了2", url: "https://youtu.be/3" },
  ]
  const row = (title: string) => `[data-live=status] .row[data-id^="${title}"]`
  const count = (page: Page, v: string) => page.locator(`[data-a=filter][data-v=${v}]`)
  const deleted = async (request: APIRequestContext) => (await state(request)).requests
  const start = async (page: Page) => {
    await Promise.all([page.waitForResponse("**/login/session"), page.goto("/")])
    await show(page, "jobs")
  }
  test.beforeEach(async ({ page, request }) => {
    await setState(request, { jobs })
    await start(page)
  })

  test("左へ払うと消え、6 秒たつとサーバの記録も消す", async ({ page, request }) => {
    await swipe(page, row("失敗/1"), -200, 10)
    await expect(page.locator(row("失敗/1"))).toHaveCount(0)
    await expect(count(page, "failed")).toHaveText("失敗 0")
    await expect(page.locator("#main h1")).toHaveText("状況")
    await expect(page.locator("#nav i")).toHaveCount(0)
    await expect(act(page, "retry", "")).toHaveCount(0)
    // 一覧を読み直しても、隠したままにする
    await wait(3500)
    await expect(page.locator(row("失敗/1"))).toHaveCount(0)
    expect(await deleted(request)).toEqual([])
    await expect(page.locator("#notice")).toBeHidden({ timeout: 5000 })
    await expect.poll(() => deleted(request)).toEqual([{ delete: "失敗/1-1" }])
    await wait(3500)
    await expect(count(page, "all")).toHaveText("すべて 3")
    // 「最近」でも同じように消せる
    await show(page, "add")
    await swipe(page, "[data-live=recent] .erasable", -80, 0, 8)
    await expect(page.locator("[data-live=recent] .row")).toHaveCount(2)
  })

  test("足りない動き・縦の動きでは消えず、終わっていない行ではタブが移るだけ", async ({ page, request }) => {
    await swipe(page, row("完了1"), -55, 0, 80)
    expect(await page.locator(row("完了1")).evaluate((e: HTMLElement) => e.style.transform)).toBe("")
    await swipe(page, row("完了1"), -30, 200)
    await expect(page.locator("#main h1")).toHaveText("状況")
    await swipe(page, row("実行中"), 200, 0)
    await expect(page.locator("#main h1")).toHaveText("ダウンロード")
    await show(page, "jobs")
    await swipe(page, row("実行中"), -200, 0)
    await expect(page.locator("#main h1")).toHaveText("サイト")
    await show(page, "jobs")
    await expect(page.locator("[data-live=status] .row")).toHaveCount(4)
    expect(await deleted(request)).toEqual([])
    await expect(page.locator("#notice")).toBeHidden()
  })

  test("動かしている間は一覧を描き直さず、離した後に更新する", async ({ page, request }) => {
    const slow = swipe(page, row("完了1"), -55, 0, 550)
    await setState(request, { jobs: [{ status: "completed", title: "増えた", url: "https://youtu.be/4" }] })
    await wait(3900)
    await expect(page.locator(row("増えた"))).toHaveCount(0)
    await slow
    await expect(page.locator(row("増えた"))).toBeVisible({ timeout: 5000 })
    await expect(page.locator(row("完了1"))).toBeVisible()
  })

  test("取り消すと元の場所に戻り、サーバへは送らない", async ({ page, request }) => {
    await swipe(page, row("完了1"), -200, 0)
    await act(page, "undo").click()
    await expect(page.locator("[data-live=status] .row b")).toHaveText(["実行中", "失敗/1", "完了1", "完了2"])
    await expect(count(page, "completed")).toHaveText("完了 2")
    await tab(page, "sites")
    await wait(300)
    expect(await deleted(request)).toEqual([])
  })

  test("続けて消すと先のものが確定し、取り消しは後のものに効く", async ({ page, request }) => {
    await swipe(page, row("完了1"), -200, 0)
    await swipe(page, row("完了2"), -200, 0)
    await expect.poll(() => deleted(request)).toEqual([{ delete: "完了1-2" }])
    await act(page, "undo").click()
    await expect(page.locator(row("完了2"))).toBeVisible()
    await expect(page.locator(row("完了1"))).toHaveCount(0)
  })

  test("直後に画面を離れても、消したことが確定する", async ({ page, request }) => {
    await swipe(page, row("完了1"), -200, 0)
    await page.goto("about:blank")
    await expect.poll(() => deleted(request)).toEqual([{ delete: "完了1-2" }])
    await start(page)
    await swipe(page, row("完了2"), -200, 0)
    await page.evaluate(() => {
      Object.defineProperty(document, "hidden", { value: true, configurable: true })
      document.dispatchEvent(new Event("visibilitychange"))
    })
    await expect.poll(() => deleted(request)).toEqual([{ delete: "完了1-2" }, { delete: "完了2-3" }])
  })

  test("消せなかったら行を戻して理由を示し、すでに無ければ何も言わない", async ({ page }) => {
    let status = 409
    await page.route("**/jobs/*", (route) => route.fulfill({ status, json: { message: status === 409 ? "The job is not finished." : "No such job." } }))
    await swipe(page, row("失敗/1"), -200, 0)
    await tab(page, "jobs")
    await expect(page.locator("#notice")).toHaveText("もう一度実行されているため、消せませんでした。")
    await expect(page.locator(row("失敗/1"))).toBeVisible()
    status = 404
    await wait(300)
    await swipe(page, row("完了1"), -200, 0)
    await tab(page, "jobs")
    await wait(300)
    await expect(page.locator("#notice")).toBeHidden()
    await expect(page.locator(row("完了1"))).toHaveCount(0)
  })

  test("完了をすべて、確認のうえで消す", async ({ page, request }) => {
    await act(page, "sheet", "wipe").click()
    await expect(page.locator("#panel h1")).toHaveText("完了 2 件の記録を消しますか？")
    await act(page, "cancel").click()
    await count(page, "failed").click()
    await expect(act(page, "sheet", "wipe")).toHaveCount(0)
    await count(page, "completed").click()
    expect(await deleted(request)).toEqual([])
    await act(page, "sheet", "wipe").click()
    await act(page, "wipe").click()
    await expect(page.locator("#notice")).toHaveText("2 件の記録を消しました。")
    await expect(page.locator("#shade")).toBeHidden()
    expect(await deleted(request)).toEqual([{ delete_all: "completed" }])
    await expect(count(page, "all")).toHaveText("すべて 2")
    await expect(act(page, "sheet", "wipe")).toHaveCount(0)
  })

  test("記録を残す日数は、サーバの設定に合わせる", async ({ page, request }) => {
    await expect(page.locator("[data-live=status]")).toContainText("記録は 30 日で消えます。")
    await setState(request, { ttl: 14 * 86400 })
    await expect(page.locator("[data-live=status]")).toContainText("記録は 14 日で消えます。", { timeout: 6000 })
  })

  test("指で使う端末では、削除のボタンをフォーカスしたときだけ見せる", async ({ page }) => {
    const button = page.locator(row("完了1")).locator(".erase")
    expect((await button.boundingBox())!.width).toBeLessThanOrEqual(1)
    await page.locator(row("完了1")).locator("a").focus()
    await page.keyboard.press("Tab")
    const again = page.locator(row("完了1")).locator(".again")
    await expect(again).toBeFocused()
    expect((await again.boundingBox())!.width).toBe(44)
    await page.keyboard.press("Tab")
    await expect(button).toBeFocused()
    expect((await button.boundingBox())!.width).toBe(44)
    await page.keyboard.press("Enter")
    await expect(act(page, "undo")).toBeFocused()
    await expect(page.locator(row("完了1"))).toHaveCount(0)
  })
})

test.describe("マウスで使うとき", () => {
  test.use({ isMobile: false, hasTouch: false, viewport: { width: 1280, height: 760 } })
  test("終わった行のボタンで消し、取り消せる", async ({ page, request }) => {
    await setState(request, { jobs: [{ status: "queued", title: "待ち", url: "https://x.com/1" }, { status: "completed", title: "完了", url: "https://x.com/2" }] })
    await page.goto("/")
    await tab(page, "jobs")
    await expect(page.locator(".erase:visible")).toHaveCount(1)
    await page.getByRole("button", { name: "完了 の記録を消す" }).click()
    await expect(page.locator("[data-live=status] .row")).toHaveCount(1)
    await act(page, "undo").click()
    await expect(page.locator("[data-live=status] .row")).toHaveCount(2)
  })
})

test.describe("アプリとしてのインストール", () => {
  test("manifest に誤りが無く、アイコンが記載どおりにそろう", async ({ page }) => {
    await page.goto("/")
    await expect(page.locator("link[rel=manifest]")).toHaveAttribute("crossorigin", "use-credentials")
    const cdp = await page.context().newCDPSession(page)
    const { errors, data } = await cdp.send("Page.getAppManifest")
    expect(errors).toEqual([])
    const manifest = JSON.parse(data!)
    expect(manifest).toMatchObject({ display: "standalone", start_url: "/", scope: "/" })
    expect((await cdp.send("Page.getInstallabilityErrors")).installabilityErrors).toEqual([])
    // 絵柄は 1 色。通常用の背景は塗り、monochrome 用の背景は透明
    const read = (src: string) => page.evaluate(async (src) => {
      const image = new Image(); image.src = src; await image.decode()
      const c = Object.assign(document.createElement("canvas"), { width: image.naturalWidth, height: image.naturalHeight }).getContext("2d")!
      c.drawImage(image, 0, 0)
      const at = (x: number, y: number) => [...c.getImageData(x * c.canvas.width, y * c.canvas.height, 1, 1).data]
      const all = c.getImageData(0, 0, c.canvas.width, c.canvas.height).data
      return { size: `${image.naturalWidth}x${image.naturalHeight}`, opaque: all.every((v, i) => i % 4 !== 3 || v === 255), corner: at(0.01, 0.01), play: at(0.5, 0.42), tray: at(0.5, 0.735) }
    }, src)
    const red = [178, 58, 52, 255]
    for (const { src, sizes, purpose } of manifest.icons) {
      const icon = await read(src)
      expect(icon, src).toMatchObject({ size: sizes, play: red, tray: red, opaque: purpose !== "monochrome" })
      expect(icon.corner[3], src).toBe(purpose === "monochrome" ? 0 : 255)
    }
    expect(await read((await page.locator("link[rel=apple-touch-icon]").getAttribute("href"))!)).toMatchObject({ size: "180x180", opaque: true, play: red })
    const svg = (await page.locator("link[rel=icon]").getAttribute("href"))!
    const light = await read(svg)
    await page.emulateMedia({ colorScheme: "dark" })
    const dark = await read(svg)
    expect(light).toMatchObject({ play: red, tray: red })
    expect(dark.play).toEqual(dark.tray)
    expect(dark.corner).not.toEqual(light.corner)
    expect(dark.play).not.toEqual(light.play)
  })

  test("認証の期限が切れたら、操作でも自動の更新でも「読み込み直す」を出す", async ({ page }) => {
    await page.goto("/")
    await expect(page.locator("#url")).toBeVisible()
    const login = (url: URL) => ["/jobs", "/download"].includes(url.pathname)
    await page.route(login, (route) => route.fulfill({ status: 302, headers: { location: "https://login.example/" } }))
    await expect(page.locator("#notice")).toContainText("認証の期限が切れました", { timeout: 6000 })
    // 押すまで出したままにする
    await page.waitForTimeout(6500)
    await expect(act(page, "reload")).toBeVisible()
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "send").click()
    await expect(page.locator("#msg")).toContainText("認証の期限が切れました")
    await expect(act(page, "reload")).toBeVisible()
    await page.unroute(login)
    await Promise.all([page.waitForEvent("load"), act(page, "reload").click()])
    await expect(page.locator("#notice")).toBeHidden()
  })
})

test.describe("サイトの設定", () => {
  test("切り替えと文字の欄が連動し、保存した内容が残る", async ({ page, request }) => {
    await page.goto("/")
    await edit(page, "youtube")
    const audio = page.locator("#main [data-a=quick]").nth(0)
    await audio.click()
    await expect(page.locator("#f-options")).toHaveValue("-f bv*+ba/best -x --audio-format m4a")
    await page.locator("#f-options").fill("-f  best")
    await expect(audio).toHaveAttribute("aria-checked", "false")
    await page.locator("#f-domains").fill("youtube.com、 YouTu.be")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    expect((await state(request)).sites.youtube).toMatchObject({ options: "-f  best", domains: ["youtube.com", "youtu.be"], savedir: "youtube" })
    await edit(page, "*")
    await expect(page.locator("#f-domains")).toHaveCount(0)
    await page.locator("#f-savedir").fill("misc")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    expect((await state(request)).default).toMatchObject({ options: "--windows-filenames", savedir: "misc", namefield: NAME })
  })

  test("以前の規定値のままの設定は書き換えず、音声だけにするときは外す", async ({ page }) => {
    await page.goto("/")
    await edit(page, "bilibili")
    const options = page.locator("#f-options"), quick = page.locator("#main [data-a=quick]")
    await expect(quick).toHaveCount(3)
    await options.fill("--format bv*+ba/best")
    await act(page, "save").click()
    await edit(page, "bilibili")
    await expect(options).toHaveValue("--format bv*+ba/best")
    await quick.nth(2).click()
    await expect(options).toHaveValue("--format bv*+ba/best --embed-thumbnail")
    await quick.nth(0).click()
    await expect(options).toHaveValue("--embed-thumbnail -x --audio-format m4a")
    await quick.nth(0).click()
    await expect(options).toHaveValue("--embed-thumbnail")
  })

  test("規定値を最初から入れ、空にしても規定値で送る", async ({ page, request }) => {
    await page.goto("/")
    await edit(page, "bilibili")
    const options = page.locator("#f-options"), audio = page.locator("#main [data-a=quick]").nth(0)
    await expect(options).toHaveValue(FORMAT)
    await expect(page.locator("#f-namefield")).toHaveValue(NAME)
    // 規定の形式のまま音声だけにすると映像まで取得するため、形式は外れる
    await audio.click()
    await expect(options).toHaveValue("-x --audio-format m4a")
    await act(page, "back").click()
    await act(page, "edit", "").click()
    await expect(options).toHaveValue(FORMAT)
    await expect(page.locator("#f-namefield")).toHaveValue(NAME)
    await act(page, "back").click()
    await tab(page, "add")
    await page.locator("#url").fill("https://www.bilibili.com/video/a")
    await expect(page.locator("#line")).not.toContainText("追加のオプション")
    await act(page, "once").click()
    await options.fill("")
    await page.locator("#f-namefield").fill("")
    await expect(page.locator("#f-namefield")).toHaveAttribute("placeholder", `空なら ${NAME}`)
    await act(page, "decide").click()
    await act(page, "send").click()
    await expect(page.locator("#notice")).toContainText("受け付けました")
    expect((await state(request)).requests).toEqual([{ url: "https://www.bilibili.com/video/a", options: FORMAT, namefield: NAME, async: true }])
  })

  test("Bilibili には標準のモジュールが最初から入り、編集・送信・標準に戻すことができる", async ({ page, request }) => {
    const unpack = (raw: string) => JSON.parse(Buffer.from(raw, "base64").toString("utf-8"))
    const site = async () => (await (await request.get("/settings")).json()).sites.find((s: { name: string }) => s.name === "bilibili")
    await page.goto("/")
    await edit(page, "bilibili")
    const field = page.locator("#f-module"), standard = act(page, "standard")
    await expect(field).toHaveValue(/"path": ?"\/\{lang\}\/video\/\{rest\+\}"[^]*"User-Agent:yt-dlp"/)
    const text = await field.inputValue()
    for (const width of [320, 390]) {
      await page.setViewportSize({ width, height: 760 })
      expect(await page.evaluate(() => document.querySelector("#main")!.scrollWidth <= document.querySelector("#main")!.clientWidth), `${width}px で横にはみ出さない`).toBe(true)
      expect(await field.evaluate((e) => e.scrollWidth <= e.clientWidth), `${width}px で欄の中が横に切れない`).toBe(true)
    }

    // 誤りは保存せず、書いた内容を残す
    await field.fill("{\n!")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("モジュールの 2 行目付近が、JSON の形になっていません。")
    await expect(field).toHaveValue("{\n!")
    await field.fill('{"version": 1, "steps": [{"hosts": ["b23.tv"], "path": "/"}]}')
    await act(page, "save").click()
    await expect(page.locator("#notice")).toContainText("モジュールの 1 番目に誤りがあります")

    // 保存したものを、画面から送るときに使う
    const mine = { version: 1, steps: [{ hosts: ["www.bilibili.com"], path: "/{rest+}", options: ["--add-headers", "X-Note:日本語"] }] }
    await field.fill(JSON.stringify(mine))
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    expect((await site()).module).toEqual(mine)
    const send = async () => {
      await tab(page, "add")
      await page.locator("#url").fill("https://www.bilibili.com/ja/video/a")
      const sent = page.waitForRequest((r) => r.url().endsWith("/download"))
      await act(page, "send").click()
      await expect(page.locator("#notice")).toContainText("受け付けました")
      return (await sent).postDataJSON()
    }
    expect(unpack((await send()).module)).toEqual(mine)

    // 標準に戻すと、写しを送らない
    await edit(page, "bilibili")
    await standard.click()
    await expect(field).toHaveValue(text)
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    expect((await site()).module).toEqual((await site()).standard_module)
    expect(await send()).not.toHaveProperty("module")

    // 今回だけ止める
    await page.locator("#url").fill("https://www.bilibili.com/ja/video/a")
    await act(page, "once").click()
    await page.locator("#panel #f-module").fill('{"version": 1, "steps": []}')
    await act(page, "decide").click()
    const sent = page.waitForRequest((r) => r.url().endsWith("/download"))
    await act(page, "send").click()
    expect(unpack((await sent).postDataJSON().module)).toEqual({ version: 1, steps: [] })
    expect((await site()).module).toEqual((await site()).standard_module)
  })

  test("標準のモジュールが無いサイトの欄は空", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await expect(page.locator("#f-module")).toHaveValue("")
    await expect(page.locator("#main [data-a=standard]")).toHaveCount(0)
  })

  test("空の欄に自動で付くオプションを薄く示し、保存はしない", async ({ page, request }) => {
    await page.goto("/")
    await edit(page, "niconico")
    const options = page.locator("#f-options")
    await options.fill("")
    await expect(options).toHaveAttribute("placeholder", /^自動で付くオプション:\n--format bv\*\+ba\/best --merge-output-format mp4\n--no-playlist\n/)
    for (const width of [320, 390]) {
      await page.setViewportSize({ width, height: 800 })
      expect(await options.evaluate((e) => e.scrollHeight <= e.clientHeight), `${width}px で欠けない`).toBe(true)
    }
    await page.locator("#f-savedir").fill("nico")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    expect((await state(request)).sites.niconico).toMatchObject({ options: "", savedir: "nico" })
  })

  test("使えないオプションは保存せず、書いた内容を残す", async ({ page, request }) => {
    const before = await state(request)
    await page.goto("/")
    await edit(page, "youtube")
    await page.locator("#f-options").fill("--exec ls")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("--exec は使えません。")
    await expect(page.locator("#f-options")).toHaveValue("--exec ls")
    expect((await state(request)).sites).toEqual(before.sites)
  })

  test("追加したサイトだけを、確認のうえで削除できる", async ({ page, request }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await expect(page.locator("#main [data-v=del]")).toHaveCount(0)
    await act(page, "back").click()
    await act(page, "edit", "").click()
    await page.locator("#f-name").fill("だめ")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toContainText("英数字")
    await page.locator("#f-name").fill("vimeo")
    await page.locator("#f-domains").fill("vimeo.com")
    await act(page, "save").click()
    await edit(page, "vimeo")
    await act(page, "sheet", "del").click()
    await act(page, "cancel").click()
    await act(page, "sheet", "del").click()
    await act(page, "remove").click()
    await expect(page.locator("#notice")).toHaveText("削除しました。")
    await expect(page.locator('#main [data-v="vimeo"]')).toHaveCount(0)
    expect((await state(request)).sites.vimeo).toBeUndefined()
    // 閉じた画面が履歴に残っていない
    await act(page, "edit", "x").click()
    await page.goBack()
    await expect(page.locator("#main h1")).toHaveText("サイト")
  })
})

test.describe("欄のヘルプ", () => {
  const help = (page: Page, k: string) => page.locator(`[data-a=help][data-v=${k}]:visible`)
  const row = (page: Page, text: string) => page.locator("#help .pick").filter({ has: page.getByText(text, { exact: true }) })

  test("決まった欄にだけボタンが出て、別の欄を押すと中身が替わる", async ({ page }) => {
    const shown = (root: string) => page.locator(`${root} [data-a=help]`).evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset.v))
    await page.goto("/")
    await edit(page, "youtube")
    expect(await shown("#main")).toEqual(["domains", "quick", "options", "savedir", "namefield", "module"])
    await expect(help(page, "savedir")).toHaveAccessibleName("保存先のフォルダ の説明")
    await help(page, "savedir").click()
    await expect(page.locator("#help")).toContainText("1 段だけ")
    await expect(page.locator("#help .pick")).toHaveCount(0)
    await help(page, "namefield").click()
    await expect(page.locator("#help .top")).toHaveText("ファイル名")
    await expect(help(page, "namefield")).toHaveAttribute("aria-expanded", "true")
    await expect(help(page, "savedir")).toHaveAttribute("aria-expanded", "false")
    await help(page, "namefield").click()
    await expect(page.locator("#help")).toBeHidden()
    await act(page, "back").click()
    await act(page, "edit", "").click()
    expect(await shown("#main")).toEqual(["name", "domains", "quick", "options", "savedir", "namefield", "module"])
    await act(page, "back").click()
    await edit(page, "*")
    expect(await shown("#main")).toEqual(["quick", "options", "savedir", "namefield", "module"])
  })

  test("開いたまま入力でき、画面を離れると閉じる", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await help(page, "options").click()
    await page.locator("#f-savedir").fill("書きかけ")
    await page.locator("#main [data-a=quick]").nth(2).click()
    await expect(page.locator("#help")).toBeVisible()
    await expect(row(page, "サムネイルを埋め込む")).toHaveAttribute("aria-pressed", "true")
    await page.locator("#f-options").fill("--embed-metadata")
    await expect(row(page, "サムネイルを埋め込む")).toHaveAttribute("aria-pressed", "false")
    await expect(row(page, "題名や投稿者などを埋め込む")).toHaveAttribute("aria-pressed", "true")
    // 閉じても書きかけの値は残り、カーソルは押したボタンへ戻る
    await act(page, "closeHelp").focus()
    await page.keyboard.press("Escape")
    await expect(page.locator("#help")).toBeHidden()
    await expect(help(page, "options")).toBeFocused()
    await expect(page.locator("#f-savedir")).toHaveValue("書きかけ")
    await help(page, "options").click()
    await page.goBack()
    await expect(page.locator("#main h1")).toHaveText("サイト")
    await expect(page.locator("#help")).toBeHidden()
    await edit(page, "youtube")
    await help(page, "options").click()
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
    await expect(page.locator("#help")).toBeHidden()
  })

  test("「今回だけ変える」では、Escape で枠だけが先に閉じる", async ({ page }) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    await help(page, "options").click()
    await row(page, "画質を 720p までにする").click()
    await expect(page.locator("#f-options")).toHaveValue("-f bv*+ba/best --merge-output-format mp4 -S res:720")
    await page.keyboard.press("Escape")
    await expect(page.locator("#help")).toBeHidden()
    await expect(page.locator("#panel")).toBeVisible()
    await help(page, "options").click()
    await act(page, "decide").click()
    await expect(page.locator("#help")).toBeHidden()
    await expect(page.locator("#line")).toContainText("今回だけ変更")
  })

  test("オプションの行を押すと、区切って入り、同じ種類は置き換わり、もう一度で外れる", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    const options = page.locator("#f-options")
    await help(page, "options").click()
    const steps: [string, string][] = [
      ["画質を 1080p までにする", "-f bv*+ba/best --merge-output-format mp4 -S res:1080"],
      ["画質を 720p までにする", "-f bv*+ba/best --merge-output-format mp4 -S res:720"],
      ["古い機器でも再生しやすい H.264 を選ぶ", "-f bv*+ba/best --merge-output-format mp4 -S res:720 -S vcodec:h264"],
      ["mkv にまとめる", "-f bv*+ba/best -S res:720 -S vcodec:h264 --merge-output-format mkv"],
      ["画質を 720p までにする", "-f bv*+ba/best -S vcodec:h264 --merge-output-format mkv"],
      ["日本語の音声があれば選ぶ", "-S vcodec:h264 --merge-output-format mkv --format bv*+ba[language^=ja]/bv*+ba/best"],
    ]
    for (const [name, value] of steps) { await row(page, name).click(); await expect(options).toHaveValue(value) }
    // 空の欄には規定値が使われるので、規定値に足す
    await options.fill("")
    await expect(row(page, "mp4 にまとめる（規定）")).toHaveAttribute("aria-pressed", "true")
    await row(page, "日本語と英語の字幕を保存する").click()
    await expect(options).toHaveValue(FORMAT + " --write-subs --sub-langs ja,en")
    await options.fill("")
    await row(page, "音声だけを mp3 で保存する").click()
    await expect(options).toHaveValue("-x --audio-format mp3")
  })

  test("表のどの行も、保存で断られない", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await help(page, "options").click()
    const rows = page.locator("#help .pick"), count = await rows.count()
    expect(count).toBeGreaterThan(30)
    for (let i = 0; i < count; i++) if (await rows.nth(i).getAttribute("aria-pressed") === "false") await rows.nth(i).click()
    await act(page, "save").click()
    await expect(page.locator("#notice")).toHaveText("保存しました。")
  })

  test("ファイル名の行は、カーソルの位置に入り、外すと空のかっこが消える", async ({ page }) => {
    await page.goto("/")
    await edit(page, "bilibili")
    const name = page.locator("#f-namefield")
    await help(page, "namefield").click()
    await row(page, "投稿者").click()
    await expect(name).toHaveValue("%(title)s [%(id)s] %(uploader)s")
    await row(page, "動画の ID").click()
    await expect(name).toHaveValue("%(title)s %(uploader)s")
    await name.focus()
    await page.keyboard.press("Home")
    await row(page, "投稿日（20261226 の形）").click()
    await expect(name).toHaveValue("%(upload_date)s %(title)s %(uploader)s")
    await expect(name).toBeFocused()
  })

  test("どの幅でも、枠が欄と保存のボタンに重ならず、したいことを省略しない", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    for (const [width, height] of [[320, 640], [390, 844], [390, 420], [800, 700], [990, 930], [1000, 760], [1280, 800]]) {
      await page.setViewportSize({ width, height })
      for (const k of ["domains", "options", "namefield"]) {
        await help(page, k).click()
        const at = `${width}x${height} ${k}`
        const box = await page.evaluate((k) => {
          const of = (s: string) => document.querySelector(s)!.getBoundingClientRect()
          const h = of("#help"), main = document.querySelector("#main")!, m = main.getBoundingClientRect(), css = getComputedStyle(main)
          const foot = of("#foot"), field = of("#f-" + k), nav = of("#nav")
          const hit = (r: DOMRect) => r.height > 0 && h.left < r.right && r.left < h.right && h.top < r.bottom && r.top < h.bottom
          return { inside: h.left >= 0 && h.top >= 0 && h.right <= innerWidth && h.bottom <= innerHeight,
            // 欄が見えうる範囲: 境界線と内側の余白を除いた、スクロールする部分
            page: hit(new DOMRect(m.left, m.top, m.width - parseFloat(css.paddingRight), main.clientHeight)),
            foot: hit(foot), nav: hit(nav), field: field.top >= m.top && field.top < m.top + main.clientHeight,
            wide: document.documentElement.scrollWidth > innerWidth,
            cut: [...document.querySelectorAll("#help .pick span")].some((e) => e.scrollWidth > e.clientWidth + 1) }
        }, k)
        expect(box, at).toEqual({ inside: true, page: false, foot: false, nav: false, field: true, wide: false, cut: false })
        await act(page, "closeHelp").click()
      }
    }
  })

  test("英語の表示では、説明と表に日本語が残らない", async ({ page }) => {
    await page.goto("/")
    await act(page, "lang", "en").click()
    await edit(page, "youtube")
    for (const k of ["domains", "quick", "options", "savedir", "namefield"]) {
      await help(page, k).click()
      expect(await page.locator("#help").innerText()).not.toMatch(/[ぁ-んァ-ヶ一-龠]/)
    }
  })
})

test.describe("スワイプと戻る操作", () => {
  const openOnce = async (page: Page) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
  }

  test("下へ十分に動かすと、変更を取り消して閉じる", async ({ page }) => {
    await openOnce(page)
    await page.locator("#panel [data-a=quick]").nth(0).click()
    await swipe(page, ".grab", 0, 200)
    await expect(page.locator("#shade")).toBeHidden()
    await expect(page.locator("#line")).not.toContainText("今回だけ変更")
    // 決定した変更は、次に取り消しても残る
    await act(page, "once").click()
    await page.locator("#panel [data-a=quick]").nth(0).click()
    await act(page, "decide").click()
    await act(page, "once").click()
    await page.locator("#panel [data-a=quick]").nth(1).click()
    await swipe(page, "#panel h2", 0, 200)
    await expect(page.locator("#line")).toContainText("音声だけ")
    await expect(page.locator("#line")).not.toContainText("字幕")
  })

  test("足りない動きと、スクロールの途中では閉じない", async ({ page }) => {
    await openOnce(page)
    await swipe(page, ".grab", 0, 55, 80)
    await expect(page.locator("#panel")).toBeVisible()
    expect(await page.locator("#panel").evaluate((e: HTMLElement) => e.style.transform)).toBe("")
    await page.locator("#panel").evaluate((e) => { e.scrollTop = 100 })
    await swipe(page, "#panel [data-a=quick]", 0, 220)
    await expect(page.locator("#panel")).toBeVisible()
  })

  test("すばやく払うと、短くても閉じる", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await swipe(page, "#main h1", 80, 0, 60)
    await expect(page.locator("#foot")).toBeVisible()
    await swipe(page, "#main h1", 80, 0, 8)
    await expect(page.locator("#foot")).toBeHidden()
  })

  test("上へ動かしても、画面全体は動かず下のタブも持ち上がらない", async ({ page }) => {
    await page.goto("/")
    const navTop = () => page.locator("#nav").evaluate((e) => e.getBoundingClientRect().top)
    const before = await navTop()
    await swipe(page, "#main h1", 0, -160)
    // 文書そのものは、スクロールもはみ出しもしない (iPhone の Safari で、下のタブまで持ち上がっていた)
    expect(await page.evaluate(() => { window.scrollTo(0, 80); return window.scrollY })).toBe(0)
    expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight)).toBe(true)
    expect(await navTop()).toBe(before)
  })

  test("サイトの設定は右へ動かすと戻り、保存していない変更に戻れる", async ({ page }) => {
    await page.goto("/")
    await edit(page, "youtube")
    await swipe(page, "#main h1", 20, 200)
    await expect(page.locator("#foot")).toBeVisible()
    await swipe(page, "#main h1", 200, 10)
    await expect(page.locator("#main h1")).toHaveText("サイト")
    await expect(page.locator("#notice")).toBeHidden()
    await edit(page, "youtube")
    await page.locator("#f-savedir").fill("changed")
    await swipe(page, "#main h1", 200, 10)
    await act(page, "resume").click()
    await expect(page.locator("#f-savedir")).toHaveValue("changed")
    await act(page, "back").click()
    await expect(page.locator("#notice")).toContainText("保存せずに戻りました")
  })

  test("ブラウザの戻る操作で、欄、編集の順に 1 つずつ戻る", async ({ page, request }) => {
    const s = (await state(request)).sites
    await setState(request, { sites: { ...s, mine: { ...s.x, name: "mine", label: "mine", preset: false } } })
    await page.goto("/")
    await edit(page, "mine")
    await act(page, "sheet", "del").click()
    await page.goBack()
    await expect(page.locator("#shade")).toBeHidden()
    await expect(page.locator("#foot")).toBeVisible()
    await page.goBack()
    await expect(page.locator("#main h1")).toHaveText("サイト")
    await expect(page.locator('#main [data-v="mine"]')).toHaveCount(1)
  })
})

test.describe("タブのスワイプ", () => {
  const title = (page: Page) => page.locator("#main h1")
  const jobs = [
    { status: "in_progress", title: "実行中", url: "https://x.com/1" },
    { status: "completed", title: "完了1", url: "https://youtu.be/2" },
  ]
  const start = async (page: Page) => {
    await Promise.all([page.waitForResponse("**/login/session"), page.goto("/")])
    await expect(title(page)).toHaveText("ダウンロード")
    await wait(100)  // 開いた直後の描き直しで、触れている要素が消えないようにする
  }
  /** 指を触れて dx だけ動かし、離さずにおく。続きは lift で離す。 */
  const hold = (page: Page, selector: string, dx: number) =>
    page.locator(selector).first().evaluate((e, dx) => {
      const r = e.getBoundingClientRect()
      const fire = (type: string, d: number) => {
        const t = new Touch({ identifier: 1, target: e, clientX: r.left + 60 + d, clientY: r.top + 10 })
        e.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === "touchend" ? [] : [t], changedTouches: [t] }))
      }
      fire("touchstart", 0); fire("touchmove", dx / 2); fire("touchmove", dx)
      ;(window as any).lift = () => fire("touchend", dx)
    }, dx)
  const lift = (page: Page) => page.evaluate(() => (window as any).lift())
  const offset = (page: Page) => page.locator("#main").evaluate((e: HTMLElement) => e.style.transform)

  test("左右のスワイプで隣へ移り、両端から先へは動かない", async ({ page }) => {
    await start(page)
    await page.locator("#url").fill("https://youtu.be/a")
    await swipe(page, "#main h1", 200, 0)
    await expect(title(page)).toHaveText("ダウンロード")
    await swipe(page, "#main h1", -200, 10)
    await expect(title(page)).toHaveText("状況")
    await expect(page.locator("#nav [aria-current=page]")).toHaveText("状況")
    await swipe(page, "#main h1", -200, 0)
    await expect(title(page)).toHaveText("サイト")
    await swipe(page, "#main h1", -200, 0)
    await expect(title(page)).toHaveText("通知")
    await hold(page, "#main h1", -200)
    expect(await offset(page)).toBe("")
    await lift(page)
    await expect(title(page)).toHaveText("通知")
    await swipe(page, "#main h1", 200, 0)
    await expect(title(page)).toHaveText("サイト")
    // 一覧の行の上でも移り、行は押したことにならない
    await swipe(page, "#main [data-a=edit]", 200, 0)
    await expect(title(page)).toHaveText("状況")
    await swipe(page, "#main h1", 200, 0)
    await expect(page.locator("#url")).toHaveValue("https://youtu.be/a")
  })

  test("すばやく払うと短くても移り、足りない動きと縦の動きでは移らない", async ({ page }) => {
    await start(page)
    await swipe(page, "#main h1", -80, 0, 60)
    expect(await offset(page)).toBe("")
    await swipe(page, "#main h1", -30, 200)
    await expect(title(page)).toHaveText("ダウンロード")
    await expect(page.locator("#under")).toBeHidden()
    await swipe(page, "#main h1", -80, 0, 8)
    await expect(title(page)).toHaveText("状況")
  })

  test("移った先は、先頭から表示する", async ({ page, request }) => {
    await setState(request, { jobs: Array.from({ length: 20 }, (_, i) => ({ status: "queued", title: `完了${i}`, url: "https://youtu.be/2" })) })
    await start(page)
    await show(page, "jobs")
    await page.locator("#main").evaluate((e) => { e.scrollTop = 400 })
    await swipe(page, "[data-live=status] .row >> nth=8", 200, 0)
    await expect(title(page)).toHaveText("ダウンロード")
    expect(await page.locator("#main").evaluate((e) => e.scrollTop)).toBe(0)
  })

  test("入力中の欄では移らない", async ({ page }) => {
    await start(page)
    await page.locator("#url").fill("https://youtu.be/a")
    await swipe(page, "#url", -200, 0)
    await expect(title(page)).toHaveText("ダウンロード")
    await expect(page.locator("#url")).toBeFocused()
  })

  test("動かしている間は後ろに移る先を示し、描き直さない", async ({ page, request }) => {
    await setState(request, { jobs })
    await start(page)
    await hold(page, "#main h1", -100)
    expect(await offset(page)).toBe("translateX(-100px)")
    await expect(page.locator("#under h1")).toHaveText("状況")
    await setState(request, { jobs: [{ status: "completed", title: "増えた", url: "https://youtu.be/4" }] })
    await page.waitForResponse("**/jobs")
    await page.waitForResponse("**/jobs")
    await expect(page.locator("#main [data-live=recent]")).not.toContainText("増えた")
    await lift(page)
    await expect(page.locator("#under")).toBeHidden()
    await expect(page.locator("#under *")).toHaveCount(0)
    expect(await offset(page)).toBe("")
    await expect(title(page)).toHaveText("ダウンロード")
    await expect(page.locator("#main [data-live=recent]")).toContainText("増えた", { timeout: 5000 })
    // 入力欄のある画面を後ろに示しても、同じ id は 1 つだけ
    await tab(page, "jobs")
    await hold(page, "#main h1", 100)
    await expect(page.locator("#under h1")).toHaveText("ダウンロード")
    expect(await page.evaluate(() => {
      const ids = [...document.querySelectorAll("[id]")].map((e) => e.id)
      return ids.filter((id, i) => ids.indexOf(id) !== i)
    })).toEqual([])
    await lift(page)
  })

  test("触れている要素が途中で消えても、元の位置に戻り、自動更新が続く", async ({ page, request }) => {
    await setState(request, { jobs })
    await start(page)
    await show(page, "jobs")
    await hold(page, "[data-live=status] .row b", 50)  // すばやく離しても、払ったとみなされない量
    expect(await offset(page)).toBe("translateX(50px)")
    await page.locator("[data-live=status] .row b").first().evaluate((e) => e.remove())
    await lift(page)
    await expect.poll(() => offset(page)).toBe("")
    await expect(title(page)).toHaveText("状況")
    await setState(request, { jobs: [{ status: "completed", title: "増えた", url: "https://youtu.be/4" }] })
    await expect(page.locator("[data-live=status]")).toContainText("増えた", { timeout: 6000 })
  })

  test("下から開いた欄と、サイトの設定の画面では移らない", async ({ page }) => {
    await start(page)
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    for (const dx of [-200, 200]) await swipe(page, "#panel h1", dx, 0)
    await expect(page.locator("#panel")).toBeVisible()
    await expect(title(page)).toHaveText("ダウンロード")
    await act(page, "cancel").click()
    await edit(page, "youtube")
    await swipe(page, "#main h1", -200, 0)
    await expect(page.locator("#foot")).toBeVisible()
    await swipe(page, "#main h1", 200, 0)
    await expect(title(page)).toHaveText("サイト")
  })

  test("広い画面では移らない", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 760 })
    await start(page)
    await hold(page, "#main h1", -300)
    expect(await offset(page)).toBe("")
    await lift(page)
    await expect(title(page)).toHaveText("ダウンロード")
  })

  test("ブラウザが起こす本物の指の動きでも、移動・削除・縦のスクロールが分かれる", async ({ page, request }) => {
    await setState(request, { jobs: Array.from({ length: 20 }, (_, i) => ({ status: "completed", title: `完了${i}`, url: "https://youtu.be/2" })) })
    await start(page)
    const cdp = await page.context().newCDPSession(page)
    const drag = async (x: number, y: number, dx: number, dy: number) => {
      await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] })
      for (let i = 1; i <= 10; i++) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: x + (dx * i) / 10, y: y + (dy * i) / 10 }] })
      await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] })
    }
    await drag(300, 40, -200, 0)
    await expect(title(page)).toHaveText("状況")
    await expect(page.locator("#under")).toBeHidden()
    const rows = page.locator("[data-live=status] .row")
    await expect(rows).toHaveCount(20)
    await drag(300, 400, -200, 0)
    await expect(rows).toHaveCount(19)
    await expect(title(page)).toHaveText("状況")
    await drag(200, 500, 0, -300)
    await expect.poll(() => page.locator("#main").evaluate((e) => e.scrollTop)).toBeGreaterThan(100)
    await expect(title(page)).toHaveText("状況")
    await drag(100, 400, 200, 0)
    await expect(page.getByRole("alertdialog")).toBeVisible()
    await expect(title(page)).toHaveText("状況")
  })
})

test.describe("iPhone のホーム画面から開いたとき", () => {
  test.beforeEach(({ page }) => page.addInitScript(() => Object.defineProperty(navigator, "standalone", { value: true })))

  test("履歴を積まず、スワイプとボタンで戻れる", async ({ page }) => {
    await page.goto("/")
    const length = await page.evaluate(() => history.length)
    await edit(page, "youtube")
    await swipe(page, "#main h1", 200, 10)
    await expect(page.locator("#main h1")).toHaveText("サイト")
    await edit(page, "youtube")
    await act(page, "back").click()
    await tab(page, "add")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
    await swipe(page, ".grab", 0, 200)
    await expect(page.locator("#shade")).toBeHidden()
    await act(page, "once").click()
    await act(page, "decide").click()
    await edit(page, "youtube")
    await act(page, "save").click()
    await expect(page.locator("#notice")).toContainText("保存しました")
    await expect(page.locator("#main h1")).toHaveText("サイト")
    expect(await page.evaluate(() => history.length)).toBe(length)
  })

  test("下端の横棒と時計に、操作や見出しが重ならない", async ({ page }) => {
    // Chromium には余白が無いため、iPhone の値(上 59px、下 34px)を当てる
    const cdp = await page.context().newCDPSession(page)
    await cdp.send("Emulation.setSafeAreaInsetsOverride" as never, { insets: { top: 59, bottom: 34 } } as never)
    await page.goto("/")
    const label = () => page.locator("#nav svg").first().evaluate((e) => {
      const r = document.createRange(); r.selectNodeContents(e.parentElement!)
      return innerHeight - r.getBoundingClientRect().bottom
    })
    expect(await label()).toBeGreaterThan(20)
    expect((await page.locator("#main").boundingBox())!.y).toBe(59)
    await edit(page, "youtube")
    const save = (await act(page, "save").boundingBox())!
    expect(760 - save.y - save.height).toBeGreaterThan(20)
  })
})

test.describe("ログインとのつながり", () => {
  test("送った URL がログインを求めたら案内し、保存すると再び実行する", async ({ page, request }) => {
    await setState(request, { login_required: true })
    await page.goto("/")
    await page.locator("#url").fill("https://www.nicovideo.jp/watch/sm1")
    await act(page, "send").click()
    await expect(page.locator("#panel")).toContainText("ニコニコ のログインが必要です")
    await act(page, "needLogin").click()
    await expect(page.locator("#run")).toBeVisible()
    // ログイン中は、ほかの入力欄を置かない
    await expect(page.locator("#app input, #app textarea")).toHaveCount(0)
    await page.locator("#commit").click()
    await expect(page.locator("#notice")).toContainText("ログインを保存しました")
    await expect(page.locator("#main .row").first()).toContainText("待機中")
    expect((await state(request)).requests.at(-1)).toEqual({ retry: ["intake0"] })
  })

  test("login_url からは該当するサイトを開くだけで、ブラウザは起動しない", async ({ page, request }) => {
    await page.goto("/?profile=niconico&start_url=" + encodeURIComponent("https://www.nicovideo.jp/"))
    await expect(page.locator("#main h1")).toHaveText("ニコニコ")
    expect(await session(request)).toBe("idle")
    expect(new URL(page.url()).search).toBe("")
  })

  test("一覧に無いサイトは、設定を作ってからログインへ進む", async ({ page, request }) => {
    await page.goto("/?start_url=" + encodeURIComponent("https://www.nicovideo2.example/login"))
    await expect(page.locator("#f-name")).toHaveValue("nicovideo2")
    await expect(page.locator("#f-domains")).toHaveValue("nicovideo2.example")
    await act(page, "save").click()
    await expect(page.locator("#f-start")).toHaveValue("https://www.nicovideo2.example/login")
    expect(await session(request)).toBe("idle")
    await act(page, "startFirst").click()
    await expect(page.locator("#run")).toBeVisible()
    await expect(page.locator("#site")).toHaveText("nicovideo2")
    await page.locator("#cancel").click()
    await expect(page.locator("#notice")).toContainText("何も保存していません")
  })

  test("ブラウザを開けなかったら理由を示し、もう一度押せる", async ({ page, request }) => {
    await request.post("/login/test/config", { data: { fail_start: true } })
    await page.goto("/")
    await edit(page, "niconico")
    await act(page, "login").click()
    await expect(page.locator("#notice")).toContainText("起動できませんでした")
    await request.post("/login/test/config", { data: {} })
    await act(page, "login").click()
    await expect(page.locator("#run")).toBeVisible()
  })
})

test.describe("表示", () => {
  for (const width of [360, 768, 1280]) {
    test(`幅 ${width}px で横にはみ出さない`, async ({ page, request }) => {
      await page.setViewportSize({ width, height: 760 })
      await setState(request, { jobs: [{ status: "failed", title: "長い題名".repeat(20) + "x".repeat(120), url: "https://x.com/" + "a".repeat(200), error: "e".repeat(200) }, { status: "completed", title: "長い題名".repeat(20), url: "https://x.com/1" }],
        schedule: [{ url: "https://x.com/" + "a".repeat(200) }] })
      const fits = async (name: string) => expect(await page.evaluate(() => ["html", "#main", "#panel"]
        .map((q) => document.querySelector(q)!).filter((e) => e.scrollWidth > e.clientWidth).length), name).toBe(0)
      await page.goto("/")
      await page.locator("#url").fill("https://youtu.be/" + "a".repeat(200))
      await fits("送信")
      await act(page, "once").click(); await fits("今回だけ"); await act(page, "cancel").click()
      await tab(page, "jobs"); await fits("状況")
      await act(page, "sheet", "later").click(); await fits("後で実行"); await act(page, "cancel").click()
      await act(page, "sheet", "wipe").click(); await fits("完了をすべて消す"); await act(page, "cancel").click()
      await tab(page, "sites"); await fits("サイト")
      await act(page, "edit", "youtube").click(); await fits("編集")
    })
  }

  test("どちらの配色でも、読める明暗の差がある", async ({ page }) => {
    const worst = () => page.evaluate(() => {
      const css = getComputedStyle(document.documentElement)
      const lum = (name: string) => {
        const hex = css.getPropertyValue(name).trim().replace(/^#(.)(.)(.)$/, "#$1$1$2$2$3$3")
        const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
      }
      const pairs = [["--ink", "--bg"], ["--ink", "--panel"], ["--ink", "--field"], ["--sub", "--bg"], ["--sub", "--panel"], ["--mark", "--bg"], ["--mark", "--panel"],
        ["--err", "--bg"], ["--err", "--panel"], ["--done", "--panel"], ["--done", "--donebg"], ["--goink", "--go"]]
      return Math.min(...pairs.map(([a, b]) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05) }))
    })
    const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
    await page.emulateMedia({ colorScheme: "light" })
    await page.goto("/")
    const light = await background()
    expect(await worst()).toBeGreaterThanOrEqual(4.5)
    await page.emulateMedia({ colorScheme: "dark" })
    expect(await background()).not.toBe(light)
    expect(await worst()).toBeGreaterThanOrEqual(4.5)
  })
})

test.describe("言語", () => {
  const japanese = (page: Page) => page.evaluate(() => {
    const text = [...document.querySelectorAll<HTMLElement>("#main, #foot, #nav, #notice, #panel")].map((e) => e.innerText)
    const labels = [...document.querySelectorAll("[aria-label], [placeholder]")].filter((e) => !e.closest(".lang"))
      .flatMap((e) => [e.getAttribute("aria-label"), e.getAttribute("placeholder")])
    return [...text, ...labels].join("\n").match(/.*[ぁ-んァ-ヶ一-龠].*/g)
  })

  test("切り替えると描き直し、入力中の URL と選んだ言語を保つ", async ({ page }) => {
    await page.goto("/")
    await expect(page.locator("#main h1")).toHaveText("ダウンロード")
    await page.locator("#url").fill("https://www.youtube.com/watch?v=a")
    await act(page, "lang", "en").click()
    await expect(page.locator("#main h1")).toHaveText("Download")
    await expect(page.locator("#line")).toContainText("YouTube settings")
    await expect(page.locator("#url")).toHaveValue("https://www.youtube.com/watch?v=a")
    await expect(page.locator("html")).toHaveAttribute("lang", "en")
    await page.reload()
    await expect(act(page, "lang", "en")).toHaveAttribute("aria-pressed", "true")
    await act(page, "lang", "ja").click()
    await expect(page.locator("#main h1")).toHaveText("ダウンロード")
  })

  for (const [locale, title] of [["ja-JP", "ダウンロード"], ["en-GB", "Download"], ["fr-FR", "Download"]]) {
    test.describe(locale, () => {
      test.use({ locale })
      test(`ブラウザの言語が ${locale} なら「${title}」と表示する`, async ({ page }) => {
        await page.goto("/")
        await expect(page.locator("#main h1")).toHaveText(title)
      })
    })
  }

  test.describe("英語", () => {
    test.use({ locale: "en-US", viewport: { width: 360, height: 760 } })
    test("どの画面にも日本語が残らず、幅 360px に収まる", async ({ page, request }) => {
      await setState(request, { schedule: [{ url: "https://x.com/a" }, { url: "https://x.com/b" }], jobs: [
        { status: "failed", title: "a", url: "https://www.nicovideo.jp/watch/sm1", error_code: "login_required", auth_profile: "niconico" },
        { status: "failed", title: "b", url: "https://x.com/b", error: "解析の途中でサーバが再起動しました。", failed_count: 3 },
        { status: "in_progress", title: "c", url: "https://example.com/c" }, { status: "completed", title: "d", url: "https://example.com/d" }] })
      const ok = async (name: string) => {
        expect(await japanese(page), name).toBeNull()
        expect(await page.evaluate(() => ["html", "#main", "#panel"].map((q) => document.querySelector(q)!).filter((e) => e.scrollWidth > e.clientWidth).length), name).toBe(0)
      }
      await page.goto("/")
      await page.locator("#url").fill("https://www.nicovideo.jp/watch/sm1"); await ok("送信")
      await act(page, "once").click(); await ok("今回だけ"); await act(page, "cancel").click()
      await tab(page, "jobs"); await ok("状況")
      await act(page, "sheet", "later").click(); await ok("後で実行"); await act(page, "cancel").click()
      await act(page, "sheet", "wipe").click(); await ok("完了をすべて消す"); await act(page, "cancel").click()
      await swipe(page, ".erasable", -200, 0); await ok("記録の削除")
      await tab(page, "sites"); await ok("サイト")
      await act(page, "edit", "niconico").click(); await ok("編集")
      await page.locator("#f-options").fill("--exec"); await act(page, "save").click()
      await expect(page.locator("#notice")).toContainText("--exec"); await ok("使えないオプション")
      await act(page, "back").click(); await act(page, "edit", "").click(); await ok("追加")
      await act(page, "save").click(); await expect(page.locator("#notice")).toContainText("letters"); await ok("名前の誤り")
    })
  })
})
