import { expect, test } from "@playwright/test"

for (const [locale, first, other, link] of [
  ["ja-JP", "スマートフォンから動画のアドレスを送ると、自分のPCが保存します。", "Send a video address from your phone, and your own computer saves it.", "install.md"],
  ["en-US", "Send a video address from your phone, and your own computer saves it.", "スマートフォンから動画のアドレスを送ると、自分のPCが保存します。", "install_en.md"],
] as const) {
  test.describe(locale, () => {
    test.use({ locale, viewport: { width: 360, height: 740 } })

    test("ブラウザの言語で表示し、切り替えた言語を覚える", async ({ page }) => {
      await page.goto("/")
      await expect(page.getByText(first)).toBeVisible()
      await expect(page.getByText(other)).toBeHidden()
      await expect(page.locator("img:visible")).toHaveAttribute("src", locale === "ja-JP" ? "send.png" : "send_en.png")
      await expect(page.locator(`a[href$="/docs/manual/${link}"]:visible`).first()).toBeVisible()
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
