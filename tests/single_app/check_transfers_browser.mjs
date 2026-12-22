// Offline Playwright test. Set WEBKIT=1 to exercise the iOS browser engine.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const {chromium, webkit} = createRequire(import.meta.url)('playwright');
const pages = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B','-c',`
import json
from functools import partial
import queue_browser_fixture as fixture
from queue_views import transfer_list

def render(lang):
    page = fixture.render(lang)
    tr = partial(fixture.translate, locale=lang)
    assert transfer_list([], tr) == ''
    def row(direction, stage, current, total, account='Person A'):
        return dict(direction=direction, stage=stage, current=current, total=total, account=account)
    rows = [row('upload', 'receiving', 750000000, 2000000000),
            row('download', 'reading', 1024, 4096, 'מאיה'),
            row('download', 'preparing', 0, None)]
    for i, row_data in enumerate(rows): row_data["cancel_id"] = str(i+1)*32
    rows[0].update(bytes_per_second=1250000, remaining_seconds=1000)
    rows[1].update(bytes_per_second=512, remaining_seconds=6)
    def insert(html):
        root = '<section class="queue-list">'
        return html.replace(root, root + transfer_list(rows, tr, 'fixture'), 1)
    page['html'] = insert(page['html'])
    page['active'] = insert(page['listing'])
    rows[:] = [row('upload','dispatching',100,100), row('download','complete',4096,4096),
               row('upload','failed',99,100,'<img src=x>' + 'א'*65), row('upload','unconfirmed',100,100)]
    page['updated'] = insert(page['listing'])
    return page
print(json.dumps({lang: render(lang) for lang in ('en','he')}))
`], {cwd:fileURLToPath(new URL('.', import.meta.url)),encoding:'utf8'}));

const screenshots = process.env.SCREENSHOTS;
if (screenshots) mkdirSync(screenshots, {recursive:true});
const browser = process.env.WEBKIT ? await webkit.launch() : await chromium.launch({executablePath:process.env.CHROMIUM});
async function check(lang, width) {
  const f = pages[lang], phone = width <= 600, errors = [];
  const page = await browser.newPage({viewport:{width,height:930},isMobile:phone,hasTouch:phone,
    colorScheme:phone?'dark':'light',serviceWorkers:'block'});
  page.on('pageerror', e => errors.push(e.message));
  let response = f.active;
  const requests = [];
  await page.route('**/*', route => {
    const request = route.request();
    if (request.method() === 'GET' && ['https://queue.invalid/queues','https://queue.invalid/queue-list'].includes(request.url()))
      return route.fulfill({contentType:'text/html;charset=utf-8',body:request.url().endsWith('/queues') ? f.html : response});
    if (request.method() === 'POST' && request.url() === 'https://queue.invalid/cancel-transfer') {
      requests.push(Object.fromEntries(new URLSearchParams(request.postData())));
      return route.fulfill({json:{cancelled:requests.length===2},status:requests.length===2?200:409});
    }
    errors.push(request.url());
    return route.abort();
  });
  async function layout(tag) {
    assert.deepEqual(await page.evaluate(() => {
      const defects = [];
      const box = el => el.getBoundingClientRect();
      if (document.documentElement.scrollWidth > innerWidth) defects.push('overflow');
      for (const el of document.querySelectorAll('.queue-transfers *, .page-actions, .cell-actions')) {
        if (el.clientWidth && (el.scrollWidth > el.clientWidth + 1 || box(el).left < 0 || box(el).right > innerWidth))
          defects.push(el.outerHTML.slice(0,80));
      }
      for (const el of document.querySelectorAll('.queue-transfers progress')) {
        if (box(el).top - box(el.previousElementSibling).bottom < 6 ||
            box(el.nextElementSibling).top - box(el).bottom < 6) defects.push('bar spacing');
      }
      for (const el of document.querySelectorAll('.transfer-percent')) {
        if (box(el).height > parseFloat(getComputedStyle(el).lineHeight) + 1) defects.push('wrapped percentage');
      }
      const section = document.querySelector('.queue-transfers');
      if (box(section.nextElementSibling).top - box(section).bottom < 12) defects.push('queue gap');
      return defects;
    }), [], lang+width+tag);
    if (screenshots) await page.screenshot({path:screenshots+'/'+lang+width+tag+'.png', fullPage:true});
  }
  try {
    await page.goto('https://queue.invalid/queues');
    const rows = page.locator('.queue-transfers li');
    assert.equal(await rows.count(),3);
    assert.equal(await page.getByRole('progressbar',{name:/Upload|העלאה/}).count(),1);
    assert.deepEqual(await page.locator('.transfer-percent').allTextContents(),['37%','25%']);
    assert.equal(await rows.nth(2).locator('progress').getAttribute('value'),null);
    assert.ok((await rows.first().textContent()).includes('715.3 MiB / 1907.3 MiB'));
    const timings = page.locator('.transfer-timing');
    assert.equal(await timings.count(),2);
    assert.match(await timings.first().textContent(), /1.2 MiB\/s.*00:16:40/);
    assert.match(await timings.last().textContent(), /512 B\/s.*00:00:06/);
    assert.ok((await timings.first().textContent()).includes(lang==='he'?'נותרו':'left'));
    await layout('active');
    const buttons = rows.locator('.transfer-actions > button');
    assert.equal(await buttons.count(),3);
    const dialog = page.locator('.transfer-actions [popover]:popover-open');
    await buttons.first().click();
    await dialog.waitFor();
    await page.evaluate(()=>refreshQueue());
    if (screenshots) await page.screenshot({path:screenshots+'/'+lang+width+'confirm.png'});
    await dialog.locator('button[type=button]').click();
    assert.equal(requests.length,0);
    await buttons.nth(1).click();
    await dialog.locator('button:not([type=button])').click();
    await dialog.locator('[role=alert]').waitFor();
    assert.ok(await dialog.locator('button:not([type=button])').isDisabled());
    await dialog.locator('button[type=button]').click();
    await buttons.first().click();
    await dialog.locator('button:not([type=button])').click();
    await dialog.waitFor({state:'hidden'});
    assert.deepEqual(requests,['2','1'].map(id=>({token:'fixture',transfer:id.repeat(32),confirm:'yes'})));
    // Playwright screenshots can leave an empty inline style on hidden inputs.
    await page.evaluate(() => document.querySelectorAll('input[style=""]').forEach(el => el.removeAttribute("style")));
    const action = page.locator('.queue-messages-open').first();
    await action.focus();
    response = f.updated;
    await page.evaluate(() => refreshQueue());
    assert.equal(await action.evaluate(el => el === document.activeElement),true);
    assert.equal(await rows.count(),4);
    assert.equal(await buttons.count(),0);
    assert.equal(await timings.count(),0);
    assert.equal(await rows.locator('img').count(),0);
    assert.ok(!(await rows.allTextContents()).join('').includes('dashboard.'));
    assert.deepEqual(await page.locator('.transfer-percent').allTextContents(),['100%','100%','99%','100%']);
    await layout('result');
    response = f.listing;
    await page.evaluate(() => refreshQueue());
    assert.equal(await page.locator('.queue-transfers').count(),0);
    assert.deepEqual(errors,[]);
  } finally { await page.close(); }
}
try {
  for (const lang of ['en','he']) for (const width of [360,430,1280]) await check(lang,width);
  console.log('Queue transfers passed',browser.browserType().name());
} finally { await browser.close(); }
