// アプリのアイコンの PNG を、元の絵 (services/web/src/icons/icon.svg) から作る: npm run web:icons
import { readFileSync } from "node:fs"
import { fileURLToPath } from "node:url"
import { chromium } from "@playwright/test"

const DIR = fileURLToPath(new URL("../services/web/src/icons/", import.meta.url))
const svg = readFileSync(`${DIR}icon.svg`, "utf8")
const browser = await chromium.launch()
const page = await browser.newPage({ colorScheme: "light" })
// mono: 端末が色を付ける版。形だけが使われるため、背景を取り除く
for (const [name, size, css] of [["icon-180", 180, ""], ["icon-192", 192, ""], ["icon-512", 512, ""], ["mono-512", 512, "#back { display:none; }"]]) {
  await page.setViewportSize({ width: size, height: size })
  await page.setContent(`<style>body { margin:0; } svg { display:block; width:${size}px; height:${size}px; } ${css}</style>${svg}`)
  await page.screenshot({ path: `${DIR}${name}.png`, omitBackground: true })
}
await browser.close()
