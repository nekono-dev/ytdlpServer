// 再実行の操作の見た目の案を撮る(画面の実物に、案の部品を重ねる)
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const SRC = path.join(__dirname, '../../../../services/web/src');
const now = Math.floor(Date.now() / 1000);
const thumb = (c) => 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90"><rect width="160" height="90" fill="${c}"/><path d="M66 30l34 15-34 15z" fill="#fff" opacity=".85"/></svg>`);
const job = (id, status, title, c, extra = {}) => ({ id, status, title, url: 'https://www.youtube.com/watch?v=' + id, savedir: '', created_at: now - 600, finished_at: now - 300, failed_count: 0, error: '', error_code: '', auth_profile: '', thumbnail: thumb(c), ...extra });
const jobs = [
  job('a1', 'completed', '朝の散歩道を歩く [a1]', '#4a7fb5'),
  job('a2', 'completed', '30 分でできる夕飯 3 品 [a2]', '#b5704a'),
  job('a3', 'failed', 'ライブ配信の録画 [a3]', '#7a5ab5', { failed_count: 3, error: 'ERROR: unable to download video data: HTTP Error 403' }),
  job('a4', 'completed', '作業用の音楽 1 時間 [a4]', '#4a9a6a'),
];
const busy = [
  job('b1', 'in_progress', '朝の散歩道を歩く [b1]', '#4a7fb5'),
  job('b2', 'in_progress', '30 分でできる夕飯 3 品 [b2]', '#b5704a'),
  job('b3', 'in_progress', 'ライブ配信の録画 [b3]', '#7a5ab5'),
  job('b4', 'in_progress', '作業用の音楽 1 時間 [b4]', '#4a9a6a'),
];
const api = {
  '/settings': { initial: { options: '--format bv*+ba/best --merge-output-format mp4', savedir: '', namefield: '%(title)s [%(id)s]' }, default: { options: '', savedir: '', namefield: '' }, sites: [{ name: 'youtube', label: 'YouTube', domains: ['youtube.com'], options: '', savedir: '', namefield: '', login: 'valid', preset: true }] },
  '/jobs': { jobs, counts: { completed: 3, failed: 1 }, ttl: 2592000 }, '/schedule': [],
};
const CSS = `
.slot.redo { background:#2563a8; } .slot.redo .behind { display:none; }
.slot.redo > .front { position:absolute; left:20px; top:0; bottom:0; display:flex; align-items:center; gap:8px; color:#fff; font-weight:700; }
.slot.redo > .erasable { transform:translateX(132px); }
.slot.open > .erasable { transform:translateX(-132px); }
.row.running { flex-wrap:wrap; row-gap:8px; }
.prog { flex:0 0 100%; }
.prog .track { height:6px; border-radius:3px; background:var(--line); overflow:hidden; }
.prog .track i { display:block; height:100%; background:#2563a8; border-radius:3px; }
.prog .info { display:flex; justify-content:space-between; gap:8px; margin-top:4px; font-size:13px; color:var(--sub); font-variant-numeric:tabular-nums; }
.dlgshade { position:fixed; inset:0; background:#0008; display:flex; align-items:center; justify-content:center; padding:24px; z-index:5; }
.dlg { width:100%; max-width:360px; background:var(--panel); border-radius:18px; padding:20px; box-shadow:0 12px 40px #0006; }
.dlg h1 { font-size:19px !important; margin:0 0 10px !important; }
.dlg .name { font-weight:600; overflow-wrap:anywhere; } .dlg .btns { grid-template-columns:1fr 1fr; margin-top:18px; }`;
const REDO = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 6M20 5v6h-6"/></svg>';
const X = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
(async () => {
  const browser = await chromium.launch();
  for (const scheme of ['light', 'dark']) {
  const shots = [];
  for (const step of ['swipe', 'dialog', 'progress', 'notify']) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 800 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, locale: 'ja-JP', colorScheme: scheme });
    const page = await ctx.newPage();
    await page.route('**/*', (route) => {
      const p = new URL(route.request().url()).pathname;
      if (p === '/jobs' && step === 'progress') return route.fulfill({ json: { jobs: busy, counts: { in_progress: 4 }, ttl: 2592000 } });
      if (api[p]) return route.fulfill({ json: api[p] });
      const f = path.join(SRC, p === '/' ? 'index.html' : p);
      if (fs.existsSync(f)) return route.fulfill({ path: f });
      return route.fulfill({ status: 404, json: {} });
    });
    await page.goto('http://mock.local/');
    await page.click('#nav [data-v=jobs]');
    await page.waitForTimeout(800);
    await page.addStyleTag({ content: CSS });
    await page.evaluate(([step, REDO]) => {
      const row = (id) => document.querySelector(`#main .row[data-id=${id}]`);
      if (step === 'swipe') {
        const a = row('a1').parentElement; a.classList.add('redo');
        a.insertAdjacentHTML('afterbegin', `<span class="front">${REDO}再実行</span>`);
        row('a2').parentElement.classList.add('open');
      } else if (step === 'dialog') {
        document.getElementById('app').insertAdjacentHTML('beforeend', `<div class="dlgshade"><div class="dlg" role="alertdialog"><h1>もう一度ダウンロードしますか？</h1><p class="name">朝の散歩道を歩く [a1]</p><p class="sub">ダウンロード先に同じファイルがある場合は上書きされます。</p><div class="btns"><button>やめる</button><button class="go">再実行する</button></div></div></div>`);
      } else if (step === 'notify') {
        document.querySelector('#main .list').insertAdjacentHTML('beforebegin', '<div id="mocks"></div>');
        for (const e of [...document.querySelectorAll('#main .list, #main .seg, #main .full')]) e.remove();
        const sw = (on, note) => `<div class="list"><button class="row" role="switch" aria-checked="${on}"><span>この端末に通知する${note ? `<span class="sub">${note}</span>` : ''}</span><span class="sw"></span></button></div>`;
        const cap = (t) => `<p class="sub" style="margin:18px 0 6px">${t}</p>`;
        document.getElementById('mocks').innerHTML = cap('オフ') + sw(false, 'ダウンロードの完了と失敗を知らせます') + cap('オン') + sw(true, 'ダウンロードの完了と失敗を知らせます')
          + cap('端末の設定で許可されていないとき') + sw(false, '端末の設定で、このアプリの通知を許可してください')
          + cap('使えない開き方のとき（押すと setup.html を開く）') + `<div class="list"><button class="row"><span>通知を受け取るには<span class="sub">SSL とホーム画面への追加が必要です。手順を見る</span></span><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 6l6 6-6 6"/></svg></button></div>`;
      } else {
        const bar = (id, width, left, right) => { const r = row(id); r.classList.add('running');
          r.insertAdjacentHTML('beforeend', `<div class="prog"><div class="track"><i style="width:${width}%"></i></div><div class="info"><span>${left}</span><span>${right}</span></div></div>`); };
        bar('b1', 62, '映像を取得中 62%', '8.4 MB/s・残り 0:24');
        bar('b2', 45, '映像と音声を結合中 45%', '');
        bar('b3', 0, '取得中', '154 MB・2.1 MB/s');
        bar('b4', 0, '仕上げ中', '');
        row('b4').querySelector('.track i').style.cssText = 'width:30%;margin-left:40%';
        row('b3').querySelector('.track i').style.cssText = 'width:30%;margin-left:40%';
      }
    }, [step, REDO]);
    await page.waitForTimeout(300);
    shots.push((await page.screenshot()).toString('base64'));
    await ctx.close();
  }
  const titles = ['① 右へスワイプで再実行（左は今の削除のまま）', '② 完了の行は確認してから再実行', '③ 実行中の行に進み具合を表示', '④ 「状況」の一番下の通知の切り替え'];
  const page = await browser.newPage({ viewport: { width: 1675, height: 880 }, deviceScaleFactor: 2 });
  await page.setContent(`<body style="margin:0;padding:18px 20px;background:#8b919b;font:700 17px system-ui,'Noto Sans JP',sans-serif;color:#fff;display:flex;gap:25px">${shots.map((s, i) => `<div><div style="margin-bottom:10px">${titles[i]}</div><img width="390" style="border-radius:22px;display:block;box-shadow:0 6px 24px #0005" src="data:image/png;base64,${s}"></div>`).join('')}</body>`);
  await page.screenshot({ path: path.join(__dirname, `webui-${scheme}.png`) });
  }
  await windows(browser);
  await browser.close();
})();

/** Windows の画面と setup.html を撮る。 */
async function windows(browser) {
  const url = (f) => 'file://' + path.join(__dirname, f);
  for (const [hash, name] of [['', 'first-run'], ['#qr', 'certificate'], ['#settings', 'settings']]) {
    const p = await browser.newPage({ viewport: { width: 720, height: 100 }, deviceScaleFactor: 2 });
    await p.goto(url('windows.html') + hash); await p.screenshot({ path: path.join(__dirname, `windows-${name}.png`), fullPage: true }); await p.close();
  }
  const page = await browser.newPage({ viewport: { width: 390, height: 300 }, deviceScaleFactor: 2 });
  const cut = async (work, arg) => { await page.goto(url('setup.html')); await page.evaluate(work, arg); return (await page.screenshot({ fullPage: true })).toString('base64'); };
  const part = (i) => { for (const e of document.querySelectorAll('[data-s]')) if (e.dataset.s != i) e.remove(); if (i > 0) document.querySelector('header').remove(); };
  const only = ([title, text]) => { document.querySelectorAll('section, p[data-s]').forEach((e) => e.remove()); document.body.insertAdjacentHTML('beforeend', `<section><h2>${title}</h2><p style="margin:0">${text}</p></section>`); };
  const join = async (name, items) => {
    const p = await browser.newPage({ viewport: { width: items.length * 415 + 25, height: 300 }, deviceScaleFactor: 2 });
    await p.setContent(`<body style="margin:0;padding:18px 20px 24px;background:#8b919b;font:700 16px 'Noto Sans CJK JP';color:#fff;display:flex;gap:25px;align-items:flex-start">${items.map(([t, i]) => `<div><div style="margin-bottom:10px">${t}</div><img width=390 style="display:block" src="data:image/png;base64,${i}"></div>`).join('')}`);
    await p.screenshot({ path: path.join(__dirname, name), fullPage: true });
  };
  const steps = [];
  for (const [i, t] of ['Windows 版・SSL が有効（上から）', '続き 1', '続き 2', '続き 3'].entries()) steps.push([t, await cut(part, i)]);
  await join('setup-windows.png', steps);
  await join('setup-others.png', [
    ['Windows 版・SSL が無効', await cut(only, ['SSL を有効にしてください', 'PC で ytdlp Server の設定画面を開き、「基本」の「SSL を有効にする」にチェックを付けて、「保存して再起動」を押してください。'])],
    ['Docker 版・SSL なし', await cut(only, ['SSL への対応が必要です', '通知を受け取るためには、リバースプロキシ（nginx や Cloudflare Tunnel など）による SSL 対応を行ってください。'])],
    ['Docker 版・SSL あり', await cut(() => {
      document.querySelectorAll('.ip, .ca').forEach((e) => e.remove());
      document.querySelector('.n4').textContent = 1; document.querySelector('.n5').textContent = 2;
      document.querySelector('section p').textContent = '共有ボタンから「ホーム画面に追加」を選びます。'; document.querySelector('section .go').remove();
    })]]);
}
