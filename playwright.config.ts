import { defineConfig } from "@playwright/test"
import { pythonCommand } from "./tests/python-command.mjs"

// テスト用のサーバは状態を 1 つだけ持つ。テストのファイルごとに別のサーバを使い、ファイルどうしを並べて動かす
const servers = [
  { name: "browser-server", script: "fake_server.py", port: 18080, ready: "profiles" }, // 今の cookie 保存用の画面
  { name: "web-app", script: "fake_web.py", port: 18081, ready: "settings" }, // 新しい操作画面 (services/web)
  { name: "web-login", script: "fake_web.py", port: 18082, ready: "settings" },
]

export default defineConfig({
  testDir: "tests/e2e",
  workers: servers.length,
  webServer: servers.map((s) => ({
    command: `${pythonCommand()} tests/e2e/${s.script} ${s.port}`,
    url: `http://127.0.0.1:${s.port}/${s.ready}`,
    reuseExistingServer: false,
  })),
  projects: servers.map((s) => ({
    name: s.name,
    testMatch: `${s.name}.spec.ts`,
    use: { baseURL: `http://127.0.0.1:${s.port}` },
  })),
})
