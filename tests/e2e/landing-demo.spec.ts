import { expect, test as base, devices, type Page } from "@playwright/test"

// 組み立てた公開物をそのまま開き、本物の操作画面と架空のサイトを触る
const { defaultBrowserType: _a, ...iPhone } = devices["iPhone 13"]
const { defaultBrowserType: _b, ...small } = devices["iPhone SE"]
const PHONE = { ...iPhone, locale: "ja-JP" }

const test = base.extend<{ problems: string[] }>({
  // どのテストでも、画面のエラー、外への通信、模擬が知らない通信が起きたら失敗にする
  problems: [async ({ page, baseURL }, use) => {
    const problems: string[] = []
    page.on("pageerror", (e) => problems.push(`エラー: ${e.message}`))
    page.on("console", (m) => { if (m.type() === "error") problems.push(`コンソール: ${m.text()}`) })
    page.on("websocket", (w) => problems.push(`WebSocket: ${w.url()}`))
    page.on("request", (r) => {
      const url = r.url()
      if (/^(data|blob):/.test(url)) return
      if (!url.startsWith(`${baseURL}/`) || r.method() !== "GET" || !/\/$|\.(html|js|css|json|png|svg)$/.test(url)) problems.push(`通信: ${r.method()} ${url}`)
    })
    await use(problems)
    expect(problems).toEqual([])
  }, { auto: true }],
})

// 状態はページごとに分かれている。完了まで実際の時間を待つものが多いので、並べて動かす
test.describe.configure({ mode: "parallel" })

const tab = (page: Page, name: string) => page.locator(`#nav [data-v=${name}]`).click()
const step = (page: Page) => page.locator("#demo .step")
/** 架空のサイトの欄を押す。 */
async function press(page: Page, field: string, touch: boolean) {
  // 欄を寄せる動きが止まってから押す
  const place = () => page.evaluate((f) => (window as any).demoSite.placeOf(f), field)
  await expect.poll(async () => { const y = await place(); await page.waitForTimeout(60); return y === await place() }).toBe(true)
  const box = (await page.locator("#cv").boundingBox())!, x = box.x + box.width / 2, y = box.y + await place()
  if (touch) await page.touchscreen.tap(x, y); else await page.mouse.click(x, y)
}
async function scrollSite(page: Page, touch: boolean) {
  const box = (await page.locator("#cv").boundingBox())!, x = box.x + box.width / 2, from = box.y + 210
  if (!touch) { await page.mouse.move(x, from); await page.mouse.wheel(0, 300); return }
  const cdp = await page.context().newCDPSession(page)
  for (let n = 0; n < 2; n++) {
    await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y: from }] })
    for (let i = 1; i <= 6; i++) await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x, y: from - i * 25 }] })
    await page.waitForTimeout(100)  // 止めてから離し、惰性で動かないようにする
    await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] })
  }
}
async function openSite(page: Page) {
  await page.locator("[data-do=members]").click()
  await page.locator("#main [data-a=send]").click()
  await page.locator("[data-a=needLogin]").click()
  await expect(page.locator("#host")).toHaveText("video.example.com")
}

for (const [name, use, touch, en] of [
  ["スマートフォン・日本語", PHONE, true, false],
  ["スマートフォン・英語", { ...iPhone, locale: "en-US" }, true, true],
  ["幅 320px", { ...small, locale: "ja-JP" }, true, false],
  ["PC", { viewport: { width: 1280, height: 800 }, locale: "ja-JP" }, false, false],
] as const) {
  test.describe(name, () => {
    test.use(use)
    test("ログインが必要な見本を、ダミーの値でのログインから完了まで進められる", async ({ page }) => {
      test.slow()
      await page.goto("/demo/")
      await page.locator("[data-do=members]").click()
      await expect(page.locator("#main [data-a=send]")).toHaveClass(/next/)
      await page.locator("#main [data-a=send]").click()
      await expect(page.locator("#panel h1")).toHaveText(en ? "SAMPLE TV needs a login" : "SAMPLE TV のログインが必要です")
      await page.locator("[data-a=needLogin]").click()
      await expect(page.locator("#host")).toHaveText("video.example.com")

      // ログインする前には保存できない
      await page.locator("#commit").click()
      await expect(page.locator("#toast")).toContainText(en ? "Not logged in yet" : "まだログインしていません")

      await expect(page.locator("#pbtn")).toHaveClass(/next/)
      await page.locator("#pbtn").click()
      await expect(step(page)).toContainText(en ? "never real ones" : "本物は入れず")
      // ブラウザやパスワード管理アプリに、資格情報の欄と思わせない
      await expect(page.locator("input[type=password]")).toHaveCount(0)
      await expect(page.locator("#c1")).toHaveAttribute("autocomplete", "off")
      await page.locator("[data-do=dummy]").click()
      await expect(page.locator("#bar")).toBeVisible()

      if (await page.evaluate(() => !(window as any).demoSite.visible("id"))) await expect(step(page)).toContainText(en ? "Scroll" : "上へ動かし")
      await scrollSite(page, touch)
      await expect(step(page)).toHaveText(en ? "Touch the “Email” field on the site" : "サイトの「メールアドレス」の欄を押してください")
      await press(page, "id", touch)
      await expect(page.locator("#bar [data-s=id]")).toHaveClass(/next/)
      await page.locator("#bar [data-s=id]").click()
      await expect(step(page)).toContainText(en ? "Password" : "パスワード")
      await press(page, "pw", touch)
      await expect(page.locator("#bar [data-s=pw]")).toHaveClass(/next/)
      await page.locator("#bar [data-s=pw]").click()
      await expect(step(page)).toContainText(en ? "Log in" : "「ログイン」")
      await press(page, "go", touch)
      await expect(page.locator("#commit")).toHaveClass(/next/)
      await page.locator("#commit").click()

      // 保存すると、失敗していた見本が自動でやり直される
      await expect(page.locator("#notice")).toContainText(en ? "12 cookies" : "cookie 12 件")
      await tab(page, "jobs")
      const row = page.locator("#main .row[data-id=demo-1]")
      await expect(row.locator("[role=progressbar]")).toHaveAttribute("aria-valuenow", /\d+/, { timeout: 10_000 })
      await expect(row.locator(".st")).toHaveText(en ? "Done" : "完了", { timeout: 30_000 })
      await tab(page, "sites")
      await expect(page.locator("#main [data-v=sample]")).toContainText(en ? "Logged in" : "ログイン済み")
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    })
  })
}

test.describe("操作", () => {
  test.use(PHONE)
  test.beforeEach(async ({ page }) => { await page.goto("/demo/") })

  test("見本の動画を、どのタブからでも送れ、30 秒以内に完了する", async ({ page }) => {
    test.slow()
    await tab(page, "sites")
    await page.locator("[data-do=video]").click()
    await expect(page.locator("#url")).toHaveValue(/sample-1$/)
    await page.locator("#main [data-a=send]").click()
    const row = page.locator("#main .row[data-id=demo-1]")
    await expect(row.locator(".st")).toHaveText("解析中")
    await expect(row.locator(".st")).toHaveText("実行中", { timeout: 10_000 })
    await expect(row).toContainText(/映像を取得中 \d+%/)
    await expect(row.locator(".st")).toHaveText("完了", { timeout: 20_000 })
    // 一覧の動画のリンクを押しても、外のサイトは開かない
    const pages = page.context().pages().length
    await row.locator("a.link").click()
    await page.waitForTimeout(300)
    expect(page.context().pages()).toHaveLength(pages)
  })

  test("サイトの設定を変えて送れ、読み込み直すと最初に戻る", async ({ page }) => {
    await tab(page, "sites")
    await page.locator("#main [data-v=youtube]").click()
    await page.locator("#f-savedir").fill("travel")
    await page.locator("[data-a=save]").click()
    await expect(page.locator("#main [data-v=youtube]")).toContainText("保存先 travel")
    await page.locator("[data-do=video]").click()
    await page.locator("#main [data-a=send]").click()
    await expect(page.locator("#main .row[data-id=demo-1]")).toContainText("保存先 travel")
    await page.reload()
    await expect(page.locator("#main .row[data-id]")).toHaveCount(1)
    await tab(page, "sites")
    await expect(page.locator("#main [data-v=youtube]")).toContainText("保存先 youtube")
  })

  test("後で実行、再実行、記録の削除ができる", async ({ page }) => {
    await page.locator("[data-do=video]").click()
    await page.locator("#main [data-a=later]").click()
    await tab(page, "jobs")
    await page.locator("[data-a=sheet][data-v=later]").click()
    await page.locator("[data-a=runLater][data-v=all]").click()
    await expect(page.locator("#main .row[data-id=demo-1]")).toBeVisible()
    await page.locator("#main [data-a=redo][data-v=demo-0]").evaluate((e: HTMLElement) => e.click())  // スワイプできる端末では隠れている
    await page.locator("[data-a=redoNow]").click()
    await expect(page.locator("#main .row[data-id=demo-0] .st")).toHaveText("待機中")
    await page.reload()
    await tab(page, "jobs")
    await page.locator("[data-a=sheet][data-v=wipe]").click()
    await page.locator("#panel [data-a=wipe]").click()
    await expect(page.locator("#main .row[data-id]")).toHaveCount(0)
  })

  test("通知を有効にしても許可は求めず、完了が履歴に載る", async ({ page, context }) => {
    test.slow()
    await page.locator("[data-do=video]").click()
    await page.locator("#main [data-a=send]").click()
    await tab(page, "notify")
    const on = page.locator("[data-a=notify][data-v=on]")
    await on.click()
    await expect(on).toHaveAttribute("aria-checked", "true")
    await expect(page.locator("[data-live=history]")).toContainText("雪の日の山小屋", { timeout: 30_000 })
    expect(context.serviceWorkers()).toHaveLength(0)
    // 端末の本物の許可は変わっていない
    expect(await page.evaluate(() => navigator.permissions.query({ name: "notifications" }).then((p) => p.state))).not.toBe("granted")
  })

  test("手で入力してもログインでき、中止すると何も残らない", async ({ page }) => {
    await openSite(page)
    await scrollSite(page, true)
    await press(page, "go", true)  // 空のままではログインできない
    expect(await page.evaluate(() => (window as any).demoSite.loggedIn())).toBe(false)
    await press(page, "id", true)
    await page.locator("#kbd").focus()
    await page.keyboard.type("me")
    await press(page, "pw", true)
    await page.keyboard.type("x")
    await page.keyboard.press("Enter")
    await expect(step(page)).toContainText("「保存」を押してください")
    await page.locator("#cancel").click()
    await expect(page.locator("#notice")).toContainText("中止しました")
    await tab(page, "sites")
    await expect(page.locator("#main [data-v=sample]")).toContainText("ログインなし")
  })
})

test.describe("行き来", () => {
  test.use(PHONE)
  test("ランディングページの言語で開き、変えた言語を持って戻る", async ({ page }) => {
    await page.goto("/")
    await page.getByRole("button", { name: "English" }).click()
    await page.locator('a[href="demo/"]:visible').first().click()
    await expect(page.locator("#main h1")).toHaveText("Download")
    await expect(page.locator("#demo")).toContainText("nothing is really saved")
    await page.locator("[data-a=lang][data-v=ja]").click()
    await expect(page.locator("#demo")).toContainText("実際には保存されません")
    await page.locator("#demo").getByRole("link", { name: "戻る" }).click()
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("ytdlpServer")
    await expect(page.getByRole("button", { name: "日本語" })).toHaveAttribute("aria-pressed", "true")
  })
})
