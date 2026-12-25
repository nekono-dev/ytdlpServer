import { type APIRequestContext, expect, type Page, test } from "@playwright/test"

type Input = { type: string; text?: string; key?: string; width?: number; height?: number }

const tile = (page: Page, name: string) => page.locator(`.tile[data-name="${name}"] .open`)
const inputs = async (request: APIRequestContext): Promise<Input[]> => (await request.get("/test/inputs")).json()
const texts = async (request: APIRequestContext) => (await inputs(request)).filter((i) => i.type === "text").map((i) => i.text)
const configure = (request: APIRequestContext, data: object) => request.post("/test/config", { data })

/** サイトを開き、サーバ側のブラウザとつながるまで待つ。 */
async function open(page: Page, request: APIRequestContext, name = "niconico") {
  await page.goto("/")
  await tile(page, name).click()
  await expect(page.locator("#run")).toBeVisible()
  await expect.poll(async () => (await inputs(request)).some((i) => i.type === "viewport")).toBe(true)
}
/** サイトの画面の上のほうを押す(操作の帯とは重ならない場所)。 */
const tapSite = (page: Page, y = 150) => page.locator("#cv").click({ position: { x: 100, y } })

/** 欄に貼り付けたときと同じ出来事を起こす。 */
const paste = (page: Page, selector: string, text: string) =>
  page.locator(selector).evaluate((e: HTMLInputElement, t) => {
    e.value = t
    e.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertFromPaste" }))
  }, text)

async function fillCard(page: Page, id = "user@example.com", pw = "Dummy-1") {
  await page.locator("#pbtn").click()
  await paste(page, "#c1", id)
  await paste(page, "#c2", pw)
  await expect(page.locator("#bar")).toBeVisible()
}

test.beforeEach(async ({ request }) => {
  await request.delete("/session")
  await configure(request, {})
})

test.describe("サイトを選ぶ画面", () => {
  test("未保存のサイトを開いて保存すると、保存済みに変わる", async ({ page, request }) => {
    await page.goto("/")
    await expect(tile(page, "niconico")).toContainText("未保存")
    await open(page, request)
    await page.locator("#commit").click()
    await expect(page.locator("#pick")).toBeVisible()
    await expect(page.locator("#note")).toContainText("保存しました")
    await expect(tile(page, "niconico")).toContainText(/保存済み \d+\/\d+ \d+:\d+/)
  })

  test("開いている間は、ほかのサイトを押せない", async ({ page, request }) => {
    await configure(request, { start_delay: 1 })
    await page.goto("/")
    await tile(page, "niconico").click()
    await expect(tile(page, "niconico")).toContainText("開いています")
    await expect(tile(page, "youtube")).toBeDisabled()
    await expect(page.locator("#site")).toHaveText("ニコニコ")
    await expect(page.locator("#run")).toBeVisible()
  })

  test("開けなかったら理由を示し、もう一度選べる", async ({ page, request }) => {
    await configure(request, { fail_start: true })
    await page.goto("/")
    await tile(page, "niconico").click()
    await expect(page.locator("#note")).toContainText("起動できませんでした")
    await configure(request, {})
    await tile(page, "niconico").click()
    await expect(page.locator("#run")).toBeVisible()
  })

  test("login_url で示されたサイトは目立たせるだけで、開かない", async ({ page, request }) => {
    await page.goto("/?profile=niconico")
    await expect(tile(page, "niconico")).toHaveClass(/wanted/)
    await expect(page.locator(".wanted")).toHaveCount(1)
    expect((await (await request.get("/session")).json()).state).toBe("idle")

    await page.goto("/?start_url=" + encodeURIComponent("https://unknown.example/login"))
    await expect(page.locator("#start_url")).toHaveValue("https://unknown.example/login")
    expect((await (await request.get("/session")).json()).state).toBe("idle")
  })

  test("サイトを追加して保存し、削除できる", async ({ page }) => {
    await page.goto("/")
    await expect(tile(page, "niconico")).toBeVisible()
    await expect(page.locator(".del")).toHaveCount(0)
    await page.locator("#add").click()
    await page.locator("#newname").fill("nico2")
    await page.locator("#start_url").fill("https://www.nicovideo.jp/login")
    await page.locator("#newgo").click()
    await expect(page.locator("#run")).toBeVisible()
    await expect(page.locator("#newsite")).toHaveCount(0)
    await page.locator("#commit").click()
    await expect(tile(page, "nico2")).toContainText("保存済み")

    await expect(page.locator(".del")).toHaveCount(1)
    page.once("dialog", (d) => d.dismiss())
    await page.locator(".del").click()
    await expect(tile(page, "nico2")).toBeVisible()
    page.once("dialog", (d) => d.accept())
    await page.locator(".del").click()
    await expect(tile(page, "nico2")).toHaveCount(0)
  })

  test("端末の設定に合わせて配色が変わり、どちらも読める明暗の差がある", async ({ page }) => {
    const ratios = () => page.evaluate(() => {
      const css = getComputedStyle(document.documentElement)
      const lum = (name: string) => {
        const hex = css.getPropertyValue(name).trim().replace(/^#(.)(.)(.)$/, "#$1$1$2$2$3$3")
        const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
          .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
      }
      const pairs = [["--ink", "--bg"], ["--ink", "--panel"], ["--ink", "--field"], ["--sub", "--bg"], ["--sub", "--panel"], ["--mark", "--panel"],
        ["--err", "--bg"], ["--err", "--panel"], ["--done", "--bg"], ["--done", "--donebg"], ["--goink", "--go"]]
      return pairs.map(([a, b]) => {
        const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m)
        return { pair: a + " " + b, ratio: (x + 0.05) / (y + 0.05) }
      })
    })
    const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
    await page.emulateMedia({ colorScheme: "light" })
    await page.goto("/")
    const light = await background()
    for (const r of await ratios()) expect(r.ratio, "ライト " + r.pair).toBeGreaterThanOrEqual(4.5)
    await page.emulateMedia({ colorScheme: "dark" })
    expect(await background()).not.toBe(light)
    for (const r of await ratios()) expect(r.ratio, "ダーク " + r.pair).toBeGreaterThanOrEqual(4.5)
  })
})

for (const [label, viewport] of [["幅 360px", { width: 360, height: 700 }], ["PC の幅", { width: 1280, height: 800 }]] as const) {
  test.describe(`ログイン中の画面（${label}）`, () => {
    test.use({ viewport })

    test("サイトの画面が全面で、操作がすべて画面に収まる", async ({ page, request }) => {
      await open(page, request)
      const size = (await inputs(request)).filter((i) => i.type === "viewport").at(-1)
      expect(size).toMatchObject(viewport)
      for (const id of ["cancel", "back", "reload", "kbtn", "pbtn", "fold", "commit"]) {
        await expect(page.locator("#" + id)).toBeInViewport({ ratio: 1 })
        await page.locator("#" + id).click({ trial: true })
      }
      await expect(page.locator("#badge")).toContainText(/ニコニコ・残り \d+:\d\d/)
      await fillCard(page)
      for (const b of await page.locator("#bar button").all()) await expect(b).toBeInViewport({ ratio: 1 })
      expect(await page.evaluate(() => [...document.querySelectorAll("#bar button")].every((b) => b.scrollWidth <= b.clientWidth))).toBe(true)
    })

    test("たたむと小さなボタンだけが残り、隠れていた場所を押せる", async ({ page, request }) => {
      await open(page, request)
      await page.locator("#fold").click()
      for (const id of ["pill", "badge", "sheet"]) await expect(page.locator("#" + id)).toBeHidden()
      const before = (await inputs(request)).filter((i) => i.type === "probe").length
      await page.locator("#cv").click({ position: { x: viewport.width / 2, y: viewport.height - 40 } })
      await expect.poll(async () => (await inputs(request)).filter((i) => i.type === "probe").length).toBe(before + 1)
      await page.locator("#unfold").click()
      await expect(page.locator("#pill")).toBeVisible()
    })
  })
}

test.describe("ログイン中の操作", () => {
  test("別のページへ移ると、ホスト名が変わる", async ({ page, request }) => {
    await open(page, request)
    await request.post("/test/move", { data: { url: "https://account.nicovideo.jp/login?x=1" } })
    await expect(page.locator("#host")).toHaveText("account.nicovideo.jp")
    await request.post("/test/move", { data: { url: "https://accounts.example.com/" } })
    await expect(page.locator("#host")).toHaveText("accounts.example.com")
  })

  test("中止すると一覧へ戻り、保存しない", async ({ page, request }) => {
    await open(page, request, "bilibili")
    await page.locator("#cancel").click()
    await expect(page.locator("#note")).toContainText("何も保存していません")
    await expect(tile(page, "bilibili")).toContainText("未保存")
  })

  test("キーボードのボタンで、直接入力を出し入れできる", async ({ page, request }) => {
    await open(page, request)
    await page.locator("#kbtn").click()
    await expect(page.locator("#kbd")).toBeFocused()
    await page.keyboard.type("ab")
    await page.keyboard.press("Enter")
    await expect.poll(() => texts(request)).toEqual(["a", "b"])
    await page.locator("#kbtn").click()
    await expect(page.locator("#kbd")).not.toBeFocused()
  })
})

test.describe("ID とパスワードの貼り付け", () => {
  test("貼り付けで両方そろうと進み、手入力の途中では進まない", async ({ page, request }) => {
    await open(page, request)
    await page.locator("#pbtn").click()
    await expect(page.locator("#ok")).toBeDisabled()
    await page.locator("#c1").pressSequentially("me")
    await page.locator("#c2").pressSequentially("pw12")
    await page.waitForTimeout(1000)
    await expect(page.locator("#c2")).toHaveValue("pw12")
    await page.locator("#ok").click()
    await expect(page.locator("#bar")).toBeVisible()
    await page.locator("#edit").click()
    await paste(page, "#c2", "other")
    await expect(page.locator("#bar")).toBeVisible()
  })

  test("送ったほうが済みに変わり、両方送ると自動で閉じ、送り直せる", async ({ page, request }) => {
    await open(page, request)
    await fillCard(page, " user@example.com ", "Dummy-1\n")
    const id = page.locator('[data-s="id"]'), pw = page.locator('[data-s="pw"]')
    await tapSite(page)
    await id.click()
    await expect(id).toHaveText("ID 済み")
    await expect(id).toHaveClass("done")
    await expect(pw).toHaveText("パスワードを送る")
    await tapSite(page, 250)
    await pw.click()
    await expect(pw).toHaveText("パスワード済み")
    await expect(id).toHaveText("ID 済み")
    await expect(page.locator("#sheet")).toBeHidden()
    expect(await texts(request)).toEqual(["user@example.com", "Dummy-1"])

    await page.locator("#pbtn").click()
    await expect(id).toHaveText("ID を送る")
    await tapSite(page)
    await id.click()
    await expect.poll(() => texts(request)).toEqual(["user@example.com", "Dummy-1", "user@example.com"])
  })

  test("入力欄を押すまで送らず、続けて押しても 2 つ目は送らない", async ({ page, request }) => {
    await open(page, request)
    await fillCard(page)
    const id = page.locator('[data-s="id"]'), pw = page.locator('[data-s="pw"]')
    await id.click()
    await expect(page.locator("#toast")).toContainText("先に、サイトの入力欄を押してください")
    await configure(request, { editable: false })
    await tapSite(page)
    await id.click()
    expect(await texts(request)).toEqual([])
    await configure(request, { probe_delay: 0.4 })
    await tapSite(page)
    await id.click()
    await expect(id).toHaveClass("done")
    await pw.click()
    await expect(page.locator("#toast")).toContainText("次に送る入力欄")
    expect(await texts(request)).toEqual(["user@example.com"])
  })

  test("片方だけでも送れる", async ({ page, request }) => {
    await open(page, request)
    await page.locator("#pbtn").click()
    await paste(page, "#c2", "only-pw")
    await page.locator("#ok").click()
    await expect(page.locator('[data-s="id"]')).toBeDisabled()
    await tapSite(page)
    await page.locator('[data-s="pw"]').click()
    await expect(page.locator("#sheet")).toBeHidden()
    expect(await texts(request)).toEqual(["only-pw"])
  })

  test("取り消すと文字数ぶん消し、別の欄へ移ると取り消せなくなる", async ({ page, request }) => {
    await open(page, request)
    await fillCard(page, "abcd", "xyz")
    const id = page.locator('[data-s="id"]')
    const deletes = async () => (await inputs(request)).filter((i) => i.key === "Backspace").length
    await tapSite(page)
    await id.click()
    await page.locator("#undo").click()
    await expect.poll(deletes).toBe(4)
    await expect(id).toHaveText("ID を送る")
    await id.click()
    await expect(page.locator("#undo")).toBeVisible()
    await tapSite(page, 250)
    await expect(page.locator("#undo")).toHaveCount(0)
    // 両方送って閉じかけたところで取り消すと、カードは閉じずに残る
    await page.locator('[data-s="pw"]').click()
    await page.locator("#undo").click()
    await expect.poll(deletes).toBe(7)
    await page.waitForTimeout(1500)
    await expect(page.locator('[data-s="pw"]')).toHaveText("パスワードを送る")
    await expect(id).toHaveText("ID 済み")
  })

  test("ログイン操作が終わると、入れた値を消す", async ({ page, request }) => {
    await open(page, request)
    await fillCard(page)
    await page.locator("#cancel").click()
    await expect(page.locator("#pick")).toBeVisible()
    await tile(page, "youtube").click()
    await page.locator("#pbtn").click()
    await expect(page.locator("#c1")).toHaveValue("")
    await expect(page.locator("#c2")).toHaveValue("")
    expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
  })

  test("カードへの入力中は、サイトの画面の大きさを変えない", async ({ page, request }) => {
    await page.setViewportSize({ width: 400, height: 800 })
    await open(page, request)
    const heights = async () => (await inputs(request)).filter((i) => i.type === "viewport").map((i) => i.height)
    await page.locator("#pbtn").click()
    await page.setViewportSize({ width: 400, height: 450 })
    await page.waitForTimeout(500)
    expect(await heights()).toEqual([800])
    await expect(page.locator("#ok")).toBeInViewport({ ratio: 1 })
    await page.locator("#pbtn").click()
    await expect.poll(heights).toEqual([800, 450])
  })

  test("パスワードマネージャが見分けられる欄にする", async ({ page, request }) => {
    await open(page, request)
    await expect(page.locator("#login")).toHaveCount(0)
    await page.locator("#pbtn").click()
    await expect(page.locator("#login input")).toHaveCount(2)
    await expect(page.locator("#c1")).toHaveAttribute("autocomplete", "username")
    await expect(page.locator("#c2")).toHaveAttribute("autocomplete", "current-password")
    await expect(page.locator('input[type="text"]')).toHaveCount(1)
    await expect(page.locator("dialog")).toHaveCount(0)
  })
})

test.describe("スマートフォン", () => {
  test.use({ viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true })

  test("タッチで入力欄を選んで送れ、スクロールでは送れる状態にならない", async ({ page, request }) => {
    await open(page, request)
    await fillCard(page)
    const drag = (from: number, to: number) => page.locator("#cv").evaluate((cv, [a, b]) => {
      const fire = (type: string, y: number) => cv.dispatchEvent(new PointerEvent(type, { pointerId: 1, pointerType: "touch", clientX: 100, clientY: y, bubbles: true, cancelable: true }))
      cv.setPointerCapture = () => {}
      fire("pointerdown", a); fire("pointermove", b); fire("pointerup", b)
    }, [from, to])
    await drag(300, 200)
    await page.locator('[data-s="id"]').tap()
    await expect(page.locator("#toast")).toContainText("先に")
    await page.touchscreen.tap(100, 150)
    await page.locator('[data-s="id"]').tap()
    await expect(page.locator('[data-s="id"]')).toHaveClass("done")
    expect((await inputs(request)).some((i) => i.type === "touch")).toBe(true)
    await expect(page.locator("#kbd")).not.toBeFocused()
  })
})
