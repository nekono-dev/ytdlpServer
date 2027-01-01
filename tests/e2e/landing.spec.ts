import { devices, expect, test } from "@playwright/test"

const { defaultBrowserType: _, ...phone } = devices["Pixel 5"]

for (const [locale, first, other, link] of [
  ["ja-JP", "スマホで見つけたお気に入り、ずっと自分の手元に", "Your favorites, found on your phone, kept close for good", "install.md"],
  ["en-US", "Your favorites, found on your phone, kept close for good", "スマホで見つけたお気に入り、ずっと自分の手元に", "install_en.md"],
] as const) {
  test.describe(locale, () => {
    test.use({ locale, viewport: { width: 360, height: 740 } })

    test("ブラウザの言語で表示し、切り替えた言語を覚える", async ({ page }) => {
      await page.goto("/")
      await expect(page.getByText(first)).toBeVisible()
      await expect(page.getByText(other)).toBeHidden()
      await expect(page.locator("img.shot:visible")).toHaveAttribute("src", locale === "ja-JP" ? "send.png" : "send_en.png")
      await expect(page.locator(`a[href$="/docs/manual/${link}"]:visible`).first()).toBeVisible()
      // その他の入手方法は一覧3行で、Windowsの説明文のReleaseがリンクになっている
      await expect(page.locator(".dl-cards")).toHaveCount(0)
      await expect(page.locator(".dl-others .dl-row")).toHaveCount(3)
      await expect(page.locator(".dl-row").first().locator('a[href="https://github.com/nekono-dev/ytdlpServer/releases"]:visible'))
        .toHaveText("Release")
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)

      await page.getByRole("button", { name: locale === "ja-JP" ? "English" : "日本語" }).click()
      await page.reload()
      await expect(page.getByText(other)).toBeVisible()
      await expect(page.getByText(first)).toBeHidden()
    })

    test("入手するを押すと、スクロールが動いて入手の節へ着く", async ({ page }) => {
      await page.goto("/")
      const samples = page.evaluate(() => new Promise<number[]>((resolve) => {
        const seen: number[] = []
        const started = performance.now()
        const tick = () => {
          seen.push(scrollY)
          if (performance.now() - started < 2000) requestAnimationFrame(tick)
          else resolve(seen)
        }
        requestAnimationFrame(tick)
      }))
      await page.locator('a.go[href="#download"]:visible').click()
      const seen = await samples
      const target = await page.evaluate(() =>
        document.getElementById("download")!.getBoundingClientRect().top + scrollY)
      // 瞬時に跳ばず、途中の位置を通って、最後は移動先の近くに着く
      expect(seen.some((y) => y > 100 && y < target - 100)).toBe(true)
      expect(Math.abs(seen.at(-1)! - (target - 24))).toBeLessThan(80)
      await expect(page.locator("#download")).toBeFocused()
    })
  })
}

for (const [name, use] of [
  ["スマートフォン", { ...phone, viewport: { width: 360, height: 740 } }],
  ["Windows", { userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0.0.0", viewport: { width: 1280, height: 800 } }],
  ["PC", { viewport: { width: 1280, height: 800 } }],
] as const) {
  for (const [locale, label] of [["ja-JP", "操作画面を試す"], ["en-US", "Try the app screen"]] as const) {
    test.describe(`お試しページへのリンク: ${name} ${locale}`, () => {
      test.use({ ...use, locale })
      test("最初の節と入手の節の 2 か所にあり、押すと開く", async ({ page }) => {
        await page.goto("/")
        await expect(page.locator(".hero").getByRole("link", { name: label })).toBeVisible()
        const link = page.locator("#dl-main").getByRole("link", { name: label })
        await expect(link).toBeVisible()
        await expect(page.locator('a[href="demo/"]:visible')).toHaveCount(2)
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
        await link.click()
        await expect(page.locator("#url")).toBeVisible()
      })
    })
  }
}

test.describe("動きを減らす設定", () => {
  test.use({ locale: "ja-JP", viewport: { width: 360, height: 740 }, reducedMotion: "reduce" })

  test("入手するを押すと、モーションなしで入手の節へ着く", async ({ page }) => {
    await page.goto("/")
    const button = page.locator('a.go[href="#download"]:visible')
    await button.scrollIntoViewIfNeeded()
    // ボタンが見えている状態で押す (押す前のスクロールと競合させない)
    await page.waitForFunction(() => new Promise<boolean>((resolve) => {
      const y = scrollY
      setTimeout(() => resolve(scrollY === y), 150)
    }))
    await button.click()
    await expect(page.locator("#download")).toBeFocused()
    const top = await page.evaluate(() =>
      document.getElementById("download")!.getBoundingClientRect().top)
    expect(top).toBeGreaterThanOrEqual(0)
    expect(top).toBeLessThan(80)
  })
})

test.describe("リンクカード", () => {
  test.use({ locale: "ja-JP", viewport: { width: 360, height: 740 } })

  test("共有時のカードと、GitHub・Releaseへのカードがある", async ({ page, request }) => {
    await page.goto("/")
    // 共有時のリンクカード (OGP / Twitter)。日英は同じURLのため日本語で置く
    await expect(page.locator('meta[property="og:title"]')).toHaveAttribute(
      "content", "ytdlpServer")
    await expect(page).toHaveTitle("ytdlpServer")
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("ytdlpServer")
    await expect(page.locator('meta[property="og:description"]')).toHaveAttribute(
      "content", "Web 上の動画を、スマホやタブレットから簡単にPCへ保存。サイトから動画が消えても、手元に動画が残ります。")
    await expect(page.locator('meta[name="twitter:title"]')).toHaveAttribute("content", "ytdlpServer")
    await expect(page.locator('meta[property="og:image"]')).toHaveAttribute(
      "content", "https://nekono-dev.github.io/ytdlpServer/og.png")
    await expect(page.locator('meta[property="og:image:width"]')).toHaveAttribute("content", "1200")
    await expect(page.locator('meta[property="og:image:height"]')).toHaveAttribute("content", "630")
    await expect(page.locator('meta[name="twitter:card"]')).toHaveAttribute("content", "summary_large_image")
    // 見出しの横とfaviconは、アプリと同じアイコン
    await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "icon.svg")
    await expect(page.locator("h1 img.app-icon")).toHaveAttribute("src", "icon.svg")
    const icon = await request.get("/icon.svg")
    expect(icon.ok()).toBe(true)
    expect(icon.headers()["content-type"]).toContain("image/svg+xml")
    // カードの絵そのものは、このページと同じ場所から取得できる
    const image = await request.get("/og.png")
    expect(image.ok()).toBe(true)
    expect(image.headers()["content-type"]).toContain("image/png")

    // ページ内のカードはGitHubとReleaseの2枚。フッターは無い
    const cards = page.locator("a.link-card:visible")
    await expect(cards).toHaveCount(2)
    await expect(cards.nth(0)).toHaveAttribute("href", "https://github.com/nekono-dev/ytdlpServer")
    await expect(cards.nth(1)).toHaveAttribute("href", "https://github.com/nekono-dev/ytdlpServer/releases")
    await expect(page.locator("footer")).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)

    // 英語に切り替えると、カードの文言も英語になる
    await page.getByRole("button", { name: "English" }).click()
    await expect(page.locator("a.link-card:visible")).toHaveCount(2)
    await expect(page.getByText("Source code and issue reports")).toBeVisible()
    await expect(page.getByText("Windows archives and change history")).toBeVisible()
  })
})
