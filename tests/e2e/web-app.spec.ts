// 操作画面 (services/web/src/app.js・gesture.js)。
import { type APIRequestContext, expect, type Page, test } from "@playwright/test"

type State = { requests: Record<string, unknown>[]; schedule: { url: string }[]; sites: Record<string, Record<string, unknown>>; default: Record<string, string> }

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

/** 指の動きを、通信の遅れに左右されない速さで起こす。 */
const swipe = (page: Page, selector: string, dx: number, dy: number, step = 40) =>
  page.locator(selector).first().evaluate(async (e, [dx, dy, step]) => {
    const r = e.getBoundingClientRect(), x = r.left + Math.min(r.width / 2, 60), y = r.top + Math.min(r.height / 2, 60)
    const fire = (type: string, i: number) => {
      const t = new Touch({ identifier: 1, target: e, clientX: x + (dx * i) / 8, clientY: y + (dy * i) / 8 })
      e.dispatchEvent(new TouchEvent(type, { bubbles: true, cancelable: true, touches: type === "touchend" ? [] : [t], changedTouches: [t] }))
    }
    fire("touchstart", 0)
    for (let i = 1; i <= 8; i++) { await new Promise((f) => setTimeout(f, step)); fire("touchmove", i) }
    await new Promise((f) => setTimeout(f, step)); fire("touchend", 8)
    await new Promise((f) => setTimeout(f, 350))
  }, [dx, dy, step])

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
      { url: "https://www.youtube.com/watch?v=a", options: "-f bv*+ba/best --merge-output-format mp4", savedir: "youtube", async: true }])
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
    await page.locator("#panel [data-a=quick]").nth(1).click()
    await page.locator("#f-savedir").fill("audio")
    await page.locator("#f-auth").selectOption("niconico")
    await act(page, "decide").click()
    await expect(page.locator("#line")).toContainText("今回だけ変更")
    await act(page, "send").click()
    await expect(page.locator("#notice")).toContainText("受け付けました")
    const s = await state(request)
    expect(s.requests[0]).toMatchObject({ savedir: "audio", auth_profile: "niconico", options: "-f bv*+ba/best --merge-output-format mp4 -x --audio-format m4a" })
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
    await page.locator("#panel [data-a=quick]").nth(1).click()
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
    expect((await state(request)).default).toEqual({ options: "--windows-filenames", savedir: "misc", namefield: "" })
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

test.describe("サイトの設定", () => {
  test("切り替えと文字の欄が連動し、保存した内容が残る", async ({ page, request }) => {
    await page.goto("/")
    await edit(page, "youtube")
    const audio = page.locator("#main [data-a=quick]").nth(1)
    await audio.click()
    await expect(page.locator("#f-options")).toHaveValue("-f bv*+ba/best --merge-output-format mp4 -x --audio-format m4a")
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
    expect((await state(request)).default).toEqual({ options: "--windows-filenames", savedir: "misc", namefield: "" })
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

test.describe("スワイプと戻る操作", () => {
  const openOnce = async (page: Page) => {
    await page.goto("/")
    await page.locator("#url").fill("https://youtu.be/a")
    await act(page, "once").click()
  }

  test("下へ十分に動かすと、変更を取り消して閉じる", async ({ page }) => {
    await openOnce(page)
    await page.locator("#panel [data-a=quick]").nth(1).click()
    await swipe(page, ".grab", 0, 200)
    await expect(page.locator("#shade")).toBeHidden()
    await expect(page.locator("#line")).not.toContainText("今回だけ変更")
    // 決定した変更は、次に取り消しても残る
    await act(page, "once").click()
    await page.locator("#panel [data-a=quick]").nth(1).click()
    await act(page, "decide").click()
    await act(page, "once").click()
    await page.locator("#panel [data-a=quick]").nth(2).click()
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
      await setState(request, { jobs: [{ status: "failed", title: "長い題名".repeat(20) + "x".repeat(120), url: "https://x.com/" + "a".repeat(200), error: "e".repeat(200) }],
        schedule: [{ url: "https://x.com/" + "a".repeat(200) }] })
      const fits = async (name: string) => expect(await page.evaluate(() => ["html", "#main", "#panel"]
        .map((q) => document.querySelector(q)!).filter((e) => e.scrollWidth > e.clientWidth).length), name).toBe(0)
      await page.goto("/")
      await page.locator("#url").fill("https://youtu.be/" + "a".repeat(200))
      await fits("送信")
      await act(page, "once").click(); await fits("今回だけ"); await act(page, "cancel").click()
      await tab(page, "jobs"); await fits("状況")
      await act(page, "sheet", "later").click(); await fits("後で実行"); await act(page, "cancel").click()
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
        { status: "in_progress", title: "c", url: "https://example.com/c" }] })
      const ok = async (name: string) => {
        expect(await japanese(page), name).toBeNull()
        expect(await page.evaluate(() => ["html", "#main", "#panel"].map((q) => document.querySelector(q)!).filter((e) => e.scrollWidth > e.clientWidth).length), name).toBe(0)
      }
      await page.goto("/")
      await page.locator("#url").fill("https://www.nicovideo.jp/watch/sm1"); await ok("送信")
      await act(page, "once").click(); await ok("今回だけ"); await act(page, "cancel").click()
      await tab(page, "jobs"); await ok("状況")
      await act(page, "sheet", "later").click(); await ok("後で実行"); await act(page, "cancel").click()
      await tab(page, "sites"); await ok("サイト")
      await act(page, "edit", "niconico").click(); await ok("編集")
      await page.locator("#f-options").fill("--exec"); await act(page, "save").click()
      await expect(page.locator("#notice")).toContainText("--exec"); await ok("使えないオプション")
      await act(page, "back").click(); await act(page, "edit", "").click(); await ok("追加")
      await act(page, "save").click(); await expect(page.locator("#notice")).toContainText("letters"); await ok("名前の誤り")
    })
  })
})
