import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const {chromium}=createRequire(import.meta.url)('playwright');
const pages=JSON.parse(execFileSync(process.env.PYTHON||'python3',
  [fileURLToPath(new URL('./context_browser_fixture.py',import.meta.url))]));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const [lang,f] of Object.entries(pages)) for (const width of [360,1280]) {
    const page=await browser.newPage({viewport:{width,height:1200},colorScheme:width===360?'dark':'light'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    let state='ok';
    await page.route('**/*',route=>{
      const path=new URL(route.request().url()).pathname;
      if(path==='/settings') return route.fulfill({contentType:'text/html',body:f.page});
      if(path==='/context-health') return route.fulfill({contentType:'text/html',body:f[state]});
      return route.fulfill({status:204});
    });
    await page.goto('https://fixture.invalid/settings');
    const card=page.locator('.db-slot');
    await card.locator('.db-metrics').waitFor({timeout:4000});
    assert.equal(await card.locator('dd').count(),6);
    const recent=card.locator('.db-metrics > div').filter({hasText:lang==='en'?'Messages in the last 24 hours':'הודעות ב־24 השעות האחרונות'});
    assert.equal(await recent.locator('dd').innerText({timeout:3000}),'73');
    assert.match(await card.innerText(),/1,248/);
    assert.match(await card.innerText(),/\+40.0 KiB/);
    assert.deepEqual(await card.evaluate(el=>[el,...el.querySelectorAll('dt,dd,button,.db-state,.backup-row')]
      .filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.tagName)),[]);
    if(process.env.SCREENSHOTS) await card.screenshot({path:process.env.SCREENSHOTS+'/'+lang+width+'.png'});
    await page.locator('#backup-hours').fill('12');
    state='invalid';
    await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
    await card.locator('[data-state=invalid]').waitFor({timeout:4000});
    assert.equal(await page.locator('#backup-hours').inputValue(),'12');
    assert.equal(await card.locator('dd').count(),0);
    assert.deepEqual(errors,[]);
    await page.close();
  }
} finally {await browser.close()}
