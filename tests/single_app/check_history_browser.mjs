// Offline action history rendering. Requires Playwright and the project's Python.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdirSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';

const {chromium, webkit} = createRequire(import.meta.url)('playwright');
const pages = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B', '-c', String.raw`
from types import SimpleNamespace
from unittest.mock import patch
import json
from dashboard import THEME
import dashboard_layout, dashboard_responder
from translation import translate

def render(lang):
    def tr(key, **params):
        return translate(key,lang,**params)
    def row(request='',reply=''):
        return SimpleNamespace(name='Reading club', key='reading-club', stamp='2026-01-01 10:00:00 UTC',
            state='complete' if reply else 'reserved', request=request, reply=reply)
    attack = '<img src=x onerror="window.injected=true"> & <script>window.injected=true</script>'
    long = 'בשעה 15:00 ניפגש בספרייה. ' * 20 + '\n' + 'A' * 300 + '\n' + attack
    rows = (row('מתי ניפגש?', 'Tomorrow at 15:00.'), row('Where is the next meeting?',long),
            row(attack),row(),row('Line\n'*6))
    server = SimpleNamespace(library=True, action_history=SimpleNamespace(latest_first=lambda: rows))
    with patch('dashboard_responder.connection_metrics', return_value=()):
        doc = dashboard_responder.overview(server,'grok',{},tr,THEME)
    html, _ = dashboard_layout.render(doc,'/grok',{},lang,tr,True,'fixture')
    return dict(html=html,long=long,attack=attack)
print(json.dumps({lang:render(lang) for lang in ('en','he')}))
`], {cwd:fileURLToPath(new URL('../../whatsapp_mcp/', import.meta.url)),encoding:'utf8'}));
const folder = process.env.SCREENSHOTS;
if (folder) mkdirSync(folder,{recursive:true});
const browser = process.env.BROWSER==='webkit' ? await webkit.launch() : await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const lang of ['en','he']) for (const width of [360,1280]) {
    const page = await browser.newPage({viewport:{width,height:900},colorScheme:width===360?'dark':'light'});
    await page.route('**/*',route=>route.abort());
    await page.setContent(pages[lang].html);
    const cards = page.locator('article.list-cell');
    assert.equal(await cards.count(),5);
    assert.equal(await cards.locator('img,script').count(),0);
    assert.equal(await cards.nth(2).locator('dd').textContent(),pages[lang].attack);
    assert.equal(await cards.nth(3).locator('dl').count(),0);
    assert.equal(await cards.nth(4).locator('details').count(),1);
    assert.deepEqual(await cards.first().locator('dt').allTextContents(),lang==='he'?['בקשה','תשובה']:['Request','Reply']);
    assert.deepEqual(await cards.first().locator('dd div').evaluateAll(els=>els.map(e=>getComputedStyle(e).direction)),['rtl','ltr']);
    const toggle = cards.nth(1).locator('summary');
    for (const open of [false,true]) {
      if (open) await toggle.press('Enter');
      assert.equal(await cards.nth(1).locator('details[open]').count(),Number(open));
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
      assert.ok(await cards.evaluateAll(rows=>rows.every(row=>{
        const text=row.querySelector('dl');
        if (!text) return true;
        const top=text.getBoundingClientRect().top;
        return row.scrollWidth <= row.clientWidth+1 &&
          [...row.querySelectorAll('.cell-body,.cell-state,.cell-actions')].every(el=>top-el.getBoundingClientRect().bottom>=8);
      })));
      if (folder) await page.screenshot({path:folder+'/'+lang+'-'+width+'-'+open+'.png',fullPage:true});
    }
    assert.equal(await cards.nth(1).locator('details > div').textContent(),pages[lang].long);
    await toggle.press('Space');
    assert.equal(await cards.nth(1).locator('details[open]').count(),0);
    await page.close();
    console.log(lang,width,'passed');
  }
} finally { await browser.close(); }
