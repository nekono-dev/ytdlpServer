import { expect, test } from "@playwright/test"
import { pathToFileURL } from "node:url"

const page_url = pathToFileURL("landing/index.html").href

for (const [locale, first, other, link] of [
  ["ja-JP", "自宅で動画を簡単にダウンロード", "Download videos easily at home", "install.md"],
  ["en-US", "Download videos easily at home", "自宅で動画を簡単にダウンロード", "install_en.md"],
] as const) {
  test.describe(locale, () => {
    test.use({ locale, viewport: { width: 360, height: 740 } })

    test("ブラウザの言語で表示し、切り替えた言語を覚える", async ({ page }) => {
      await page.goto(page_url)
      await expect(page.getByText(first)).toBeVisible()
      await expect(page.getByText(other)).toBeHidden()
      await expect(page.locator("img:visible")).toHaveAttribute("src", locale === "ja-JP" ? "send.png" : "send_en.png")
      await expect(page.locator("a.go:visible")).toHaveAttribute("href", new RegExp(`/docs/manual/${link}$`))
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)

      await page.getByRole("button", { name: locale === "ja-JP" ? "English" : "日本語" }).click()
      await page.reload()
      await expect(page.getByText(other)).toBeVisible()
      await expect(page.getByText(first)).toBeHidden()
    })
  })
}
