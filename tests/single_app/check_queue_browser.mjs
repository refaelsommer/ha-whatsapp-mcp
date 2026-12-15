// Offline. Requires Playwright with Chromium and PYTHON set to the project's Python.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const {chromium} = createRequire(import.meta.url)('playwright');
const fixture = fileURLToPath(new URL('./queue_browser_fixture.py', import.meta.url));
const pages = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B', fixture], {encoding:'utf8'}));
const screenshots = process.env.SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, {recursive:true});
const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
const failures = [];

function geometry(dialog) {
  const host = dialog ? document.querySelector('.queue-messages:popover-open') : document.documentElement;
  const defects = [];
  if (host.scrollWidth > host.clientWidth + 1) defects.push('horizontal overflow');
  const groups = dialog ? ['.queue-messages-head', '.actions', '.queue-message-meta'] :
    ['.page-actions', '.cell-actions'];
  const box = el => el.getBoundingClientRect();
  for (const group of host.querySelectorAll(groups.join(','))) {
    const children = [...group.children].filter(el => box(el).width && box(el).height);
    for (const [i, el] of children.entries()) {
      const a = box(el);
      if (a.left < -1 || a.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 1)
        defects.push('clipping ' + el.outerHTML.slice(0,80));
      for (const other of children.slice(i+1)) {
        const b = box(other);
        const gap = Math.max(a.left-b.right,b.left-a.right,a.top-b.bottom,b.top-a.bottom);
        if (gap < 4) defects.push('gap ' + gap + 'px in ' + group.className);
      }
    }
  }
  if (dialog) {
    const [head, body, actions] = ['.queue-messages-head','.queue-messages-body','.actions']
      .map(s => box(host.querySelector(s)));
    if (box(host).top < 0 || box(host).bottom > innerHeight + 1 ||
        head.top - box(host).top < 8 || box(host).bottom - actions.bottom < 8 ||
        body.top - head.bottom < 4 || actions.top - body.bottom < 4)
      defects.push('vertical spacing');
    const area = host.querySelector('.queue-messages-body');
    if (area.scrollWidth > area.clientWidth + 1) defects.push('body overflow');
    for (const row of host.querySelectorAll('.queue-message')) {
      if (box(row).left < body.left - 1 || box(row).right > body.right + 1 ||
          row.scrollWidth > row.clientWidth + 1) defects.push('row clipping');
    }
  }
  return [...new Set(defects)];
}

async function run(lang, width, height) {
  const f = pages[lang], label = lang + '-' + width;
  const page = await browser.newPage({viewport:{width,height}, timezoneId:'Asia/Jerusalem', serviceWorkers:'block'});
  page.setDefaultTimeout(3500);
  const errors = [], calls = [];
  let rejectNext = false;
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (req.method() !== 'GET' || url.origin !== 'https://queue.invalid') {
      errors.push('unexpected origin/method'); return route.abort();
    }
    let body;
    if (url.pathname === '/queues') body = f.html;
    else if (url.pathname === '/queue-list') body = f.listing;
    else if (url.pathname === '/queue-messages') {
      const through = url.searchParams.get('through'), after = url.searchParams.get('after') || '0';
      calls.push([through,after]);
      if (rejectNext) { rejectNext = false; return route.fulfill({status:403, body:''}); }
      body = through === '27' ? f.empty : after === '25' ? f.last : f.first;
    } else {
      errors.push('unexpected path ' + url.pathname); return route.abort();
    }
    return route.fulfill({status:200,contentType:'text/html; charset=utf-8',body});
  });
  async function capture(name) {
    if (screenshots) await page.screenshot({path:screenshots+'/'+label+'-'+name+'.png',fullPage:true});
  }
  try {
    await page.goto('https://queue.invalid/queues');
    assert.equal(await page.locator('html').getAttribute('dir'), lang === 'he' ? 'rtl':'ltr');
    const buttons = page.locator('.queue-messages-open');
    assert.equal(await buttons.count(),2);
    assert.equal(await buttons.first().innerText(), lang === 'he' ? 'הודעות':'Messages');
    await capture('list');
    const defects = await page.evaluate(geometry,false);
    await buttons.first().click();
    const popup = page.locator('.queue-messages:popover-open');
    const rows = popup.locator('.queue-message');
    await rows.nth(24).waitFor({state:'attached'});
    assert.equal(await rows.nth(1).locator('.queue-preview').textContent(),f.attack);
    assert.equal(await popup.locator('img,script').count(),0);
    assert.equal(await page.evaluate(() => Boolean(window.injected)),false);
    const states = await popup.locator('.queue-message-status').allTextContents();
    assert.equal(new Set(states).size,8);
    assert.ok(states.every(s => s && !s.includes('dashboard.')));
    const stamp = rows.first().locator('time');
    assert.match(await stamp.getAttribute('title'), /11:30/);
    assert.equal(await stamp.getAttribute('aria-label'), await stamp.getAttribute('title'));
    await capture('open');
    defects.push(...await page.evaluate(geometry,true));
    await popup.locator('[data-queue-after]').click();
    await rows.filter({hasText:'Fixture 26'}).waitFor({state:'attached'});
    assert.equal(await rows.count(),26);
    assert.ok(await popup.locator('[data-queue-after]').isHidden());
    await rows.last().scrollIntoViewIfNeeded();
    await capture('end');
    const status = popup.locator('[role=status]');
    rejectNext = true;
    await popup.locator('[data-queue-refresh]').click();
    await page.waitForFunction(() => {
      const el = document.querySelector('.queue-messages:popover-open [role=status]');
      return el.textContent === el.dataset.failed;
    });
    assert.equal(await rows.count(),0);
    assert.ok(await popup.locator('[data-queue-after]').isHidden());
    await capture('failed');
    await popup.locator('[data-queue-refresh]').click();
    await page.waitForFunction(() => document.querySelectorAll('.queue-messages:popover-open .queue-message').length === 25 &&
      !document.querySelector('.queue-messages:popover-open [role=status]').textContent);
    assert.equal(await status.textContent(),'');
    await popup.locator('[popovertargetaction=hide]').click();
    await popup.waitFor({state:'hidden'});
    await buttons.nth(1).click();
    await popup.locator('.queue-message-page p').waitFor();
    assert.equal(await rows.count(),0);
    await page.keyboard.press('Escape');
    await popup.waitFor({state:'hidden'});
    assert.deepEqual(calls,[['26','0'],['26','25'],['26','0'],['26','0'],['27','0']]);
    assert.deepEqual(errors,[]);
    assert.deepEqual(defects,[]);
    console.log(label,'OK');
  } catch(e) {
    await capture('error');
    failures.push(label+' '+e.stack);
  } finally {await page.close();}
}

try {
  for (const lang of ['en','he']) for (const [w,h] of [[1366,900],[360,760]])
    await run(lang,w,h);
} finally {await browser.close();}
if (failures.length) throw Error(failures.join('\n'));
