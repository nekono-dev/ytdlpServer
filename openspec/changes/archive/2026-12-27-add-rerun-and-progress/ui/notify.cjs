// 通知タブの案を撮る(実装した画面に、案の部品を重ねる)
const { chromium } = require('playwright'); const fs = require('fs'), path = require('path');
const SRC = path.join(__dirname, '../../../../services/web/src');
const settings = { initial: { options: '', savedir: '', namefield: '' }, default: { options: '', savedir: '', namefield: '' }, sites: [] };
const BELL = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 8-3 8h18s-3-1-3-8M10 20a2 2 0 0 0 4 0"/></svg>';
(async () => {
  const browser = await chromium.launch();
  for (const scheme of ['light', 'dark']) {
    const shots = [];
    for (const step of ['off', 'on', 'onlyfail', 'empty']) {
      const ctx = await browser.newContext({ viewport: { width: 390, height: 760 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, locale: 'ja-JP', colorScheme: scheme });
      const page = await ctx.newPage();
      await page.route('**/*', (route) => {
        const u = new URL(route.request().url()).pathname;
        if (u === '/jobs') return route.fulfill({ json: { jobs: [], counts: {}, ttl: 2592000 } });
        if (u === '/settings') return route.fulfill({ json: settings });
        if (u === '/schedule') return route.fulfill({ json: [] });
        const f = path.join(SRC, u === '/' ? 'index.html' : u);
        return fs.existsSync(f) ? route.fulfill({ path: f }) : route.fulfill({ status: 404, json: {} });
      });
      await page.goto('http://mock.local/'); await page.waitForTimeout(800);
      await page.evaluate(([step, BELL]) => {
        const nav = document.getElementById('nav');
        nav.querySelectorAll('[aria-current]').forEach((b) => b.removeAttribute('aria-current'));
        nav.style.gridTemplateColumns = 'repeat(4,1fr)';
        nav.insertAdjacentHTML('beforeend', `<button aria-current="page">${BELL}通知</button>`);
        const row = (on, t, sub) => `<button class="row" role="switch" aria-checked="${on}"><span>${t}${sub ? `<span class="sub">${sub}</span>` : ''}</span><span class="sw"></span></button>`;
        const main = step !== 'off', done = step !== 'onlyfail';
        let h = '<h1>通知</h1><div class="list">' + row(main, 'この端末に通知する', 'ダウンロードの結果を知らせます') + (main ? row(done, '完了したとき') + row(true, '失敗したとき') : '') + '</div>';
        const item = (ok, title, when) => `<button class="row"><span><b style="color:var(--${ok ? 'ink' : 'err'})">${ok ? 'ダウンロードが完了しました' : 'ダウンロードに失敗しました'}</b><span class="sub">${title}</span><span class="sub">${when}</span></span></button>`;
        h += '<p class="sub" style="margin:22px 0 8px">お知らせの履歴</p>';
        h += step === 'empty' ? '<p class="sub">お知らせはまだありません。</p>' : '<div class="list">' + item(true, '朝の散歩道を歩く [a1]', '5 分前') + item(false, 'ライブ配信の録画 [a3]', '1 時間前') + item(true, '30 分でできる夕飯 3 品 [a2]', '昨日 21:14') + '</div><p class="sub" style="text-align:center;margin-top:14px">履歴は 30 日で消えます。</p>';
        document.getElementById('main').innerHTML = h;
        document.getElementById('foot').hidden = true;
      }, [step, BELL]);
      await page.waitForTimeout(300);
      shots.push((await page.screenshot()).toString('base64'));
      await ctx.close();
    }
    const titles = ['① オフ(種類の切り替えは出さない)', '② オン(両方を通知)', '③ 失敗だけを通知', '④ 履歴が無いとき'];
    const page = await browser.newPage({ viewport: { width: 1675, height: 820 }, deviceScaleFactor: 1.5 });
    await page.setContent(`<body style="margin:0;padding:18px 20px;background:#8b919b;font:700 17px 'Noto Sans CJK JP',sans-serif;color:#fff;display:flex;gap:25px">${shots.map((s, i) => `<div><div style="margin-bottom:10px">${titles[i]}</div><img width="390" style="border-radius:22px;display:block;box-shadow:0 6px 24px #0005" src="data:image/png;base64,${s}"></div>`).join('')}</body>`);
    await page.screenshot({ path: path.join(__dirname, `webui-notify-${scheme}.png`), fullPage: true });
  }
  await browser.close();
})();
