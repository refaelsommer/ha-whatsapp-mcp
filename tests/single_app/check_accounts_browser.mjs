// Offline with Playwright. Set WEBKIT=1 for a second run on the iOS browser engine.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const {chromium, webkit} = createRequire(import.meta.url)('playwright');
const fixture = fileURLToPath(new URL('./accounts_browser_fixture.py', import.meta.url));
const icon = fileURLToPath(new URL('../../whatsapp_mcp/icon.png', import.meta.url));
const pages = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B', fixture], {encoding:'utf8'}));
const screenshots = process.env.SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, {recursive:true});
const browser = process.env.WEBKIT ? await webkit.launch() : await chromium.launch({executablePath:process.env.CHROMIUM});

function geometry() {
  const failures = [];
  const box = el => el.getBoundingClientRect();
  if (document.documentElement.scrollWidth > innerWidth) failures.push('horizontal overflow');
  for (const el of document.querySelectorAll('h1, .dashboard-toolbar > :is(a,button), .section-heading, .list-cell, .add-account, .connection-summary, .cell-body, .cell-body strong')) {
    if (el.scrollWidth > el.clientWidth + 1 || box(el).right > innerWidth || box(el).left < 0)
      failures.push('clipping ' + el.className);
  }
  const nav = [...document.querySelectorAll('.dashboard-toolbar > :is(a,button)')];
  for (const [i, el] of nav.entries()) {
    const a = box(el);
    if (a.width < 44 || a.height < 44) failures.push('tap target');
    for (const sibling of nav.slice(i+1)) {
      const b = box(sibling);
      if (Math.max(a.left-b.right,b.left-a.right,a.top-b.bottom,b.top-a.bottom) < 4)
        failures.push('toolbar gap');
    }
  }
  for (const name of document.querySelectorAll('.responder-link bdi')) {
    if (box(name).height > parseFloat(getComputedStyle(name).lineHeight) + 1) failures.push('wrapped name');
  }
  if (innerWidth <= 600) {
    for (const row of document.querySelectorAll('.list-cell')) {
      const link = row.querySelector('a'), r = box(row);
      if (box(link).width < r.width - 2 || box(link).height < 44) failures.push('short row link');
      for (const fraction of [.08, .5, .92]) {
        if (document.elementFromPoint(r.x + r.width*fraction,r.y + r.height/2)?.closest('a') !== link)
          failures.push('row missed link');
      }
    }
    const summary = document.querySelector('.add-account summary');
    if (parseFloat(getComputedStyle(summary).paddingInlineEnd) < 12 ||
        getComputedStyle(summary,'::after').content === 'none') failures.push('disclosure inset');
  }
  return failures;
}

async function run(lang, width, colorScheme) {
  const f = pages[lang], phone = width <= 600;
  const tag = [lang,width,colorScheme].join('-');
  const page = await browser.newPage({viewport:{width,height:1000},colorScheme,isMobile:phone,hasTouch:phone,serviceWorkers:'block'});
  const errors = [];
  let state = 'normal';
  page.setDefaultTimeout(3500);
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url());
    if (req.method() === 'GET' && url.origin === 'https://accounts.invalid') {
      if (url.pathname === '/icon.png') return route.fulfill({path:icon});
      if (url.pathname === '/setup/person-c') return route.fulfill({contentType:'text/plain',body:'Fixture C'});
      if (url.pathname === '/' || url.pathname === '/approval-bell') {
        const body = url.pathname === '/approval-bell' ? f.updated : url.searchParams.has('q') ? f.filtered : f[state];
        return route.fulfill({contentType:'text/html; charset=utf-8',body});
      }
    }
    errors.push('unexpected request ' + url.pathname);
    return route.abort();
  });
  const capture = async name => {
    if (screenshots) await page.locator('.accounts-page').screenshot({path:screenshots+'/'+tag+'-'+name+'.png'});
  };
  const home = async mode => {
    state = mode;
    await page.goto('https://accounts.invalid/?home=1');
    const version = page.locator('header h1 .installed-version');
    await version.waitFor({state:'visible'});
    assert.match(await version.innerText(), /^v\d+\.\d+\.\d+$/);
    assert(await version.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert(await version.evaluate(el => {
      const edge = document.dir === "rtl" ? "right" : "left";
      return Math.abs(el.getBoundingClientRect()[edge] - el.parentElement.getBoundingClientRect()[edge]) <= 1;
    }));
    assert.deepEqual(await page.evaluate(geometry), [], tag+' '+mode);
    await capture(mode);
  };
  try {
    await home('normal');
    const rows = page.locator('.list-cell');
    assert.equal(await rows.count(),3);
    assert.equal(await rows.first().locator('a').getAttribute('href'),'setup/person-a');
    assert.equal(await page.locator('.account-initial').first().isVisible(), phone);
    assert.equal(await page.locator('.settings-entry span').textContent(),lang === 'he' ? 'הגדרות' : 'Settings');
    const before = await rows.first().boundingBox();
    await page.evaluate(() => refreshInbox());
    await page.locator('.message-count').waitFor();
    assert.equal(await page.locator('.message-count b').textContent(),'23');
    if (phone) assert.ok(Math.abs((await rows.first().boundingBox()).y-before.y) < 2,tag+' list shifted');
    assert.deepEqual(await page.evaluate(geometry), [], tag+' counters');
    await page.locator('.approval-bell').click();
    await page.locator('#approval-inbox:popover-open').waitFor();
    await page.keyboard.press('Escape');
    await page.locator('.add-account summary').click();
    await page.locator('textarea').waitFor();
    await capture('add');
    const input = page.getByRole('searchbox', {name:lang==='he'?'חיפוש חשבונות':'Search accounts'});
    await input.fill('person-c');
    await page.locator('.list-cell').nth(1).waitFor({state:'detached'});
    assert.equal(await rows.first().locator('a').getAttribute('href'),'setup/person-c');
    // macOS WebKit uses Option-Tab to include links in keyboard navigation.
    await page.keyboard.press(process.env.WEBKIT && process.platform === 'darwin' ? 'Alt+Tab' : 'Tab');
    assert.equal(await page.locator('a:focus-visible').getAttribute('href'),'setup/person-c');
    await capture('focus');
    if (phone) {
      const row = await rows.first().boundingBox();
      await page.touchscreen.tap(row.x+row.width/2,row.y+row.height/2);
      await page.waitForURL('https://accounts.invalid/setup/person-c');
    }
    await home('busy');
    await home('empty');
    assert.equal(await page.locator('textarea').isVisible(),true);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}

try {
  for (const lang of ['en','he']) {
    for (const width of [320,360,390,430,600,601,1280]) await run(lang,width,'dark');
    await run(lang,390,'light');
  }
  console.log(browser.browserType().name() + ': 16 account layouts, live counters, approvals, search and add account passed');
} finally { await browser.close(); }
