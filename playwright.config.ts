import { defineConfig } from "@playwright/test"
import { pythonCommand } from "./tests/python-command.mjs"

// テスト用のサーバは状態を 1 つだけ持つ。テストのファイルごとに別のサーバを使い、ファイルどうしを並べて動かす
const servers = [
  { name: "web-app", port: 18081 },
  { name: "web-login", port: 18082 },
]

export default defineConfig({
  testDir: "tests/e2e",
  workers: servers.length + 1,
  webServer: servers.map((s) => ({
    command: `${pythonCommand()} tests/e2e/fake_web.py ${s.port}`,
    url: `http://127.0.0.1:${s.port}/settings`,
    reuseExistingServer: false,
  })),
  projects: [
    ...servers.map((s) => ({
      name: s.name,
      testMatch: `${s.name}.spec.ts`,
      use: { baseURL: `http://127.0.0.1:${s.port}`, locale: "ja-JP" },
    })),
    // ランディングページはファイルを直接開くため、サーバは要らない
    { name: "landing", testMatch: "landing.spec.ts" },
  ],
})
