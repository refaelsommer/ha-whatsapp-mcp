import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const {chromium}=createRequire(import.meta.url)('playwright');
const pages=JSON.parse(execFileSync(process.env.PYTHON||'python3',
  [fileURLToPath(new URL('./context_browser_fixture.py',import.meta.url))]));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const [lang,f] of Object.entries(pages)) for (const width of [360,430,1280]) {
    const page=await browser.newPage({viewport:{width,height:1200},colorScheme:width<600?'dark':'light'});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    let state='ok',restores=0,tests=0;
    await page.route('**/*',route=>{
      const path=new URL(route.request().url()).pathname;
      if(path==='/context-preview') return route.fulfill({contentType:'text/html',body:f.review});
      if(path==='/context-retention') return route.fulfill({contentType:'text/html',body:f.saved});
      if(path==='/context-restore') {restores++;return route.fulfill({status:409});}
      if(path==='/context-alert-test') {tests++;return route.fulfill({contentType:'text/plain',body:'OK'});}
      if(path==='/settings') return route.fulfill({contentType:'text/html',body:f.page});
      if(path==='/context-health') return route.fulfill({contentType:'text/html',body:f[state]});
      return route.fulfill({status:204});
    });
    await page.goto('https://fixture.invalid/settings');
    const version = page.locator('header h1 .installed-version');
    await version.waitFor({state:'visible'});
    assert.match(await version.innerText(), /^v\d+\.\d+\.\d+$/);
    assert(await version.evaluate(el => el.scrollWidth <= el.clientWidth));
    assert(await version.evaluate(el => {
      const edge = document.dir === "rtl" ? "right" : "left";
      return Math.abs(el.getBoundingClientRect()[edge] - el.parentElement.getBoundingClientRect()[edge]) <= 1;
    }));
    const card=page.locator('.db-slot');
    await card.locator('.db-metrics').waitFor({timeout:4000});
    assert.equal(await card.locator('dd').count(),6);
    const recent=card.locator('.db-metrics > div').filter({hasText:lang==='en'?'Messages in the last 24 hours':'הודעות ב־24 השעות האחרונות'});
    assert.equal(await recent.locator('dd').innerText({timeout:3000}),'73');
    assert.match(await card.innerText(),/1,248/);
    assert.match(await card.innerText(),/\+40.0 KiB/);
    assert.deepEqual(await card.evaluate(el=>[el,...el.querySelectorAll('dt,dd,button,.db-state,.backup-row')]
      .filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>n.tagName)),[]);
    const rows=await card.locator('.backup-row').evaluateAll(rows=>rows.map(row=>
      [...row.children].map(n=>[n.offsetLeft,n.offsetWidth,n.offsetHeight])));
    assert.deepEqual(rows[0].slice(1),rows[1].slice(1));
    assert.ok(rows[0][1][1]<=80);
    if(process.env.SCREENSHOTS) await card.screenshot({path:process.env.SCREENSHOTS+'/closed'+lang+width+'.png'});
    await page.locator('.snapshot-history summary').click();
    const buttons=card.locator('[action="context-preview"] button');
    const bounds=await buttons.evaluateAll(nodes=>nodes.map(n=>{
      const b=n.getBoundingClientRect(), row=n.closest('li').getBoundingClientRect();
      return [b.left,b.right,b.left-row.left,row.right-b.right];
    }));
    assert.equal(bounds.length,2);
    assert.deepEqual(bounds[0],bounds[1]);
    assert.ok(Math.abs(bounds[0][lang==='he'?2:3])<1);
    assert.equal(await card.locator('.snapshot-history li:last-child button').count(),0);
    await page.locator('.alert-tools summary').click();
    if(process.env.SCREENSHOTS) await card.screenshot({path:process.env.SCREENSHOTS+'/'+lang+width+'.png'});
    if(process.env.SCREENSHOTS) await card.locator('.snapshot-tools').screenshot({
      path:process.env.SCREENSHOTS+'/history'+lang+width+'.png'});
    await page.locator('#backup-hours').fill('12');
    await page.locator('.alert-tools button').click();
    await page.locator('.alert-tools .snapshot-notice:not(:empty)').waitFor({timeout:3000});
    assert.equal(tests,1);
    const preview=buttons.last();
    await preview.click();
    const dialog=page.locator('.restore-review[open]');
    await dialog.waitFor({timeout:3000});
    assert.equal(await dialog.evaluate(d=>d.scrollWidth<=d.clientWidth+1),true);
    if(process.env.SCREENSHOTS) await dialog.screenshot({path:process.env.SCREENSHOTS+'/review'+lang+width+'.png'});
    await dialog.locator('[data-dismiss]').click();
    assert.equal(restores,0);
    await preview.click();
    await dialog.locator('button.remove').click();
    assert.equal(restores,0);
    await dialog.locator('input[type=checkbox]').check();
    await dialog.locator('button.remove').click();
    await page.locator('.snapshot-notice[data-error]').waitFor({timeout:3000});
    assert.equal(restores,1);
    await page.locator('#snapshot-limit').fill('4');
    await page.locator('[action="context-retention"] button').click();
    await page.locator('#snapshot-limit[value="4"]').waitFor({timeout:3000});
    state='invalid';
    await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));
    await card.locator('[data-state=invalid]').waitFor({timeout:4000});
    assert.equal(await page.locator('#backup-hours').inputValue(),'12');
    assert.equal(await card.locator('dd').count(),0);
    assert.deepEqual(errors,[]);
    await page.close();
  }
} finally {await browser.close()}
