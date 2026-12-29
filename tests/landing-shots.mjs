// ランディングページに載せる、操作画面の写真 (landing/send.png・send_en.png) と、
// 共有時のリンクカードの絵 (landing/og.png、1200×630) を作る: npm run landing:shots
// カードの絵は日本語の写真から作る。写真を撮り直したら、カードも一緒に作り直される。
// 見出しの横とfaviconのアイコン (landing/icon.svg) も、元の絵から複写して揃える。
// 画面は端末のフォントで表示するため、そのまま撮ると、撮る環境のフォントになる。
// iPhone に近い見た目にするため、英数字を Inter、日本語を Noto Sans JP に差し替えて撮る。
import { spawn } from "node:child_process"
import { copyFile, readFile } from "node:fs/promises"
import { fileURLToPath } from "node:url"
import { chromium } from "@playwright/test"
import { pythonCommand } from "./python-command.mjs"

const ROOT = fileURLToPath(new URL("..", import.meta.url))
const PORT = 18090, URL_BASE = `http://127.0.0.1:${PORT}`
const NOW = new Date("2026-01-10T15:46:00+09:00")
const FONTS = `${ROOT}node_modules/@fontsource-variable/`
const FONT_CSS = `body { font-family: "Inter Variable", "Noto Sans JP Variable" !important; } #nav i { font-family: inherit !important; }`

const svg = (body) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" width="320" height="180">${body}</svg>`
const PICTURES = {
  stove: svg(`<rect width="320" height="180" fill="#5b3a29"/><rect y="140" width="320" height="40" fill="#3d261a"/><rect x="146" width="22" height="50" fill="#222"/>
<rect x="95" y="46" width="124" height="98" rx="8" fill="#2b2b2e"/><rect x="113" y="66" width="88" height="56" rx="6" fill="#ff9d3b"/><path d="M130 122q-4-26 14-42 2 14 12 16 2-14 12-22 20 26 10 48z" fill="#ffd65c"/>`),
  snow: svg(`<rect width="320" height="180" fill="#8fb4d6"/><path d="M0 130 80 50l60 60 60-76 120 100v46H0z" fill="#dce9f4"/><path d="M0 140q160-30 320 0v40H0z" fill="#fff"/>
<rect x="128" y="104" width="68" height="44" fill="#7a4b32"/><path d="m116 106 46-34 46 34z" fill="#fff"/><rect x="152" y="120" width="18" height="28" fill="#ffd27a"/>`),
  radio: svg(`<rect width="320" height="180" fill="#c9b48f"/><rect y="138" width="320" height="42" fill="#8d6b48"/><path d="M210 52 250 12" stroke="#444" stroke-width="5"/><rect x="66" y="50" width="188" height="96" rx="12" fill="#7d2f2a"/>
<circle cx="118" cy="98" r="32" fill="#e8dcc3"/><circle cx="118" cy="98" r="14" fill="#7d2f2a"/><rect x="168" y="68" width="68" height="24" rx="3" fill="#f4e9cf"/><circle cx="184" cy="118" r="11" fill="#e8dcc3"/><circle cx="220" cy="118" r="11" fill="#e8dcc3"/>`),
}
const jobs = (stove, snow, radio) => [
  { status: "in_progress", title: stove, url: "https://www.youtube.com/watch?v=morning-01", savedir: "youtube", thumbnail: "/jobs/thumbnails/stove" },
  { status: "queued", title: snow, url: "https://www.youtube.com/watch?v=morning-02", savedir: "youtube", thumbnail: "/jobs/thumbnails/snow" },
  { status: "completed", title: radio, url: "https://www.nicovideo.jp/watch/sm9", savedir: "niconico", thumbnail: "/jobs/thumbnails/radio", minutes: 10 },
].map(({ minutes = 0, ...j }) => ({ ...j, created_at: NOW / 1000 - minutes * 60 }))
const SHOTS = [
  { file: "send.png", locale: "ja-JP", fonts: ["Inter Variable", "Noto Sans JP Variable"], jobs: jobs("薪ストーブの朝食", "雪の日の山小屋", "古いラジオを直す") },
  { file: "send_en.png", locale: "en-US", fonts: ["Inter Variable"], jobs: jobs("Wood stove meal", "Snowy cabin day", "Fixing an old radio") },
]

const server = spawn(pythonCommand(), ["tests/e2e/fake_web.py", String(PORT)], { cwd: ROOT, stdio: "inherit" })
const browser = await chromium.launch()
try {
  for (let i = 0; ; i++) {
    if (await fetch(`${URL_BASE}/settings`).then((r) => r.ok, () => false)) break
    if (i > 50 || server.exitCode !== null) throw new Error("テスト用のサーバが起動しません")
    await new Promise((f) => setTimeout(f, 200))
  }
  for (const shot of SHOTS) {
    const page = await browser.newPage({ viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, locale: shot.locale, timezoneId: "Asia/Tokyo", colorScheme: "light" })
    await page.route("**/fonts/**", (r) => r.fulfill({ path: FONTS + new URL(r.request().url()).pathname.slice("/fonts/".length) }))
    await page.route("**/jobs/thumbnails/*", (r) => r.fulfill({ contentType: "image/svg+xml", body: PICTURES[r.request().url().split("/").at(-1)] }))
    await page.clock.setFixedTime(NOW)
    await page.request.post(`${URL_BASE}/test/state`, { data: {} })
    await page.request.post(`${URL_BASE}/test/state`, { data: { jobs: shot.jobs } })
    await page.goto(URL_BASE)
    for (const name of ["inter", "noto-sans-jp"]) await page.addStyleTag({ url: `/fonts/${name}/index.css` })
    await page.addStyleTag({ content: FONT_CSS })
    await page.locator("#url").fill("https://www.youtube.com/watch?v=morning-03")
    await page.locator("#url").blur()
    await page.locator("img.thumb").nth(2).waitFor()
    await page.evaluate(() => document.fonts.ready)
    const loaded = await page.evaluate(() => [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family.replaceAll('"', "")))
    for (const f of shot.fonts) if (!loaded.includes(f)) throw new Error(`フォントを読み込めません: ${f}`)
    await page.screenshot({ path: `${ROOT}landing/${shot.file}` })
    await page.close()
    console.log(`landing/${shot.file}`)
  }
  // 共有時のリンクカード (1200×630): 左にアプリのアイコンと見出し、右に操作画面の写真
  const shot = `data:image/png;base64,${(await readFile(`${ROOT}landing/send.png`)).toString("base64")}`
  const icon = `data:image/svg+xml;base64,${(await readFile(`${ROOT}services/web/src/icons/icon.svg`)).toString("base64")}`
  await copyFile(`${ROOT}services/web/src/icons/icon.svg`, `${ROOT}landing/icon.svg`)
  console.log("landing/icon.svg")
  const card = await browser.newPage({ viewport: { width: 1200, height: 630 }, colorScheme: "light" })
  await card.route("**/fonts/**", (r) => r.fulfill({ path: FONTS + new URL(r.request().url()).pathname.slice("/fonts/".length) }))
  await card.setContent(`<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><style>
    * { box-sizing: border-box; margin: 0; }
    body { width: 1200px; height: 630px; padding: 45px 84px; background: #fff; color: #1a1e24;
      font-family: "Inter Variable", "Noto Sans JP Variable", sans-serif;
      display: grid; grid-template-columns: minmax(0, 1fr) 270px; gap: 60px; align-items: center; }
    .mark { width: 84px; height: 84px; border-radius: 24px; display: block; margin-bottom: 36px; }
    h1 { font-size: 72px; line-height: 1.18; letter-spacing: -.02em; margin-bottom: 24px; }
    .lead { font-size: 42px; line-height: 1.45; color: #1a1e24; font-weight: 700; margin-bottom: 22px; }
    .desc { font-size: 30px; line-height: 1.55; color: #565f6b; }
    img.shot { width: 270px; height: 540px; border: 2px solid #d5dae1; border-radius: 48px; }
  </style></head><body>
    <div><img class="mark" src="${icon}" alt="">
    <h1>ytdlpServer</h1>
    <p class="lead">スマホで見つけたお気に入り、<br>ずっと自分の手元に</p>
    <p class="desc">Web 上の動画を、スマホやタブレットから簡単にPCへ保存。サイトから動画が消えても、手元に動画が残ります。</p></div>
    <img class="shot" src="${shot}" alt="">
  </body></html>`)
  for (const name of ["inter", "noto-sans-jp"]) await card.addStyleTag({ url: `${URL_BASE}/fonts/${name}/index.css` })
  await card.evaluate(() => Promise.all([document.fonts.ready, ...[...document.images].map((i) => i.decode())]))
  const loaded = await card.evaluate(() => [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family.replaceAll('"', "")))
  for (const f of ["Inter Variable", "Noto Sans JP Variable"]) if (!loaded.includes(f)) throw new Error(`フォントを読み込めません: ${f}`)
  await card.screenshot({ path: `${ROOT}landing/og.png` })
  await card.close()
  console.log("landing/og.png")
} finally {
  await browser.close()
  server.kill()
}
