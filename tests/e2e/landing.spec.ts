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
  })
}
