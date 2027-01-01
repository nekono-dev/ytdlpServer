import { defineConfig } from "@playwright/test"
import { pythonCommand } from "./tests/python-command.mjs"

// テスト用のサーバは状態を 1 つだけ持つ。テストのファイルごとに別のサーバを使い、ファイルどうしを並べて動かす
const servers = [
  { name: "web-app", port: 18081, spec: "web-app", server: "fake_web" },
  { name: "web-login", port: 18082, spec: "web-login", server: "fake_web" },
  // Windows 版の入口と本物の API に対して、同じテストを実行する。操作画面だけの動きは上で確かめるため、サーバとやり取りするものに絞る
  { name: "windows-app", port: 18084, spec: "web-app", server: "fake_windows",
    grep: /送信|状況|記録の削除|サイトの設定|ログインとのつながり/,
    // 保存した文字のまま返ることを、偽の API で確かめるテスト。本物の API は続いた空白をまとめる
    grepInvert: /切り替えと文字の欄が連動し/ },
  { name: "windows-login", port: 18085, spec: "web-login", server: "fake_windows" },
]
// ランディングページは、公開するときと同じものを組み立て、HTTP で開く。ファイルを直接開くと、覚えた言語 (localStorage) が再読み込みで消えることがある
const LANDING_PORT = 18083

export default defineConfig({
  testDir: "tests/e2e",
  workers: servers.length + 1,
  webServer: [...servers.map((s) => ({
    command: `${pythonCommand()} tests/e2e/${s.server}.py ${s.port}`,
    url: `http://127.0.0.1:${s.port}/settings`,
    reuseExistingServer: false,
  })), {
    command: `${pythonCommand()} .github/scripts/build-landing.py build/landing && ${pythonCommand()} -m http.server ${LANDING_PORT} --bind 127.0.0.1 --directory build/landing`,
    url: `http://127.0.0.1:${LANDING_PORT}/`,
    reuseExistingServer: false,
  }],
  projects: [
    ...servers.map((s) => ({
      name: s.name,
      testMatch: `${s.spec}.spec.ts`,
      grep: s.grep,
      grepInvert: s.grepInvert,
      use: { baseURL: `http://127.0.0.1:${s.port}`, locale: "ja-JP" },
    })),
    { name: "landing", testMatch: "landing*.spec.ts", use: { baseURL: `http://127.0.0.1:${LANDING_PORT}` } },
  ],
})
