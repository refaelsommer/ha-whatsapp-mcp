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
from action_history import ActionHistoryEntry
import dashboard_layout, dashboard_responder
from translation import translate

def render(lang):
    def tr(key, **params):
        return translate(key,lang,**params)
    def row(request='',reply='',executor='',direct=False):
        return ActionHistoryEntry(name='Legacy Dot title' if direct else 'Reading club',
            key='personal-whatsapp-assistant' if direct else 'reading-club', executor=executor, stamp='2026-01-01 10:00:00 UTC',
            account_name='Example <A>' if direct else '', state='complete' if reply else 'reserved', request=request, reply=reply)
    attack = '<img src=x onerror="window.injected=true"> & <script>window.injected=true</script>'
    long = 'בשעה 15:00 ניפגש בספרייה. ' * 20 + '\n' + 'A' * 300 + '\n' + attack
    rows = (row('מתי ניפגש?', 'Tomorrow at 15:00.', 'grok', True), row('Where is the next meeting?',long,'dot'),
            row(attack),row(direct=True),row('Line\n'*6,executor='grok'))
    server = SimpleNamespace(library=True, accounts=SimpleNamespace(list=lambda:[('person-a','Example <A>'),('person-b','Example B')]),
        action_history=SimpleNamespace(latest_first=lambda account: rows if not account else rows[:1]))
    with patch('dashboard_responder.connection_metrics', return_value=()):
        doc = dashboard_responder.overview(server,'grok',{},tr,THEME)
    html, _ = dashboard_layout.render(doc,'/grok',{},lang,tr,True,'fixture')
    params = dict(q='Tomorrow',account='person-a')
    with patch('dashboard_responder.connection_metrics', return_value=()):
        doc = dashboard_responder.overview(server,'grok',params,tr,THEME)
    result,_ = dashboard_layout.render(doc,'/grok',params,lang,tr,True,'fixture')
    return dict(html=html,long=long,attack=attack,result=result)
print(json.dumps({lang:render(lang) for lang in ('en','he')}))
`], {cwd:fileURLToPath(new URL('../../whatsapp_mcp/', import.meta.url)),encoding:'utf8'}));
const folder = process.env.SCREENSHOTS;
if (folder) mkdirSync(folder,{recursive:true});
const browser = process.env.BROWSER==='webkit' ? await webkit.launch() : await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const lang of ['en','he']) for (const width of [360,1280]) {
    const page = await browser.newPage({viewport:{width,height:900},colorScheme:width===360?'dark':'light'});
    await page.route('**/*',route=>{
      const url=new URL(route.request().url());
      return route.fulfill({contentType:'text/html',body:url.search?pages[lang].result:pages[lang].html});
    });
    await page.goto('https://fixture.invalid/grok');
    const cards = page.locator('article.list-cell');
    assert.equal(await cards.count(),5);
    const unknown = lang==='he'?'זהות הבוט לא תועדה':'Bot not recorded';
    assert.deepEqual(await cards.locator('.history-bot').allTextContents(),['GrokBot','Dot',unknown,unknown,'GrokBot']);
    for (const index of [0,3]) {
      assert.equal(await cards.nth(index).locator('strong').textContent(),
        lang==='he'?'מענה לפניות ישירות בוואטסאפ':'Direct WhatsApp replies');
    }
    assert.ok(await cards.locator('.history-identity').evaluateAll(groups=>groups.every(group=>{
      const [bot,key]=[...group.children].map(el=>el.getBoundingClientRect());
      return group.scrollWidth<=group.clientWidth+1 && Math.max(bot.left-key.right,key.left-bot.right,key.top-bot.bottom)>=4;
    })));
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
    const account=page.locator('select[name=account]');
    assert.equal(await account.inputValue(),'');
    assert.ok(await account.evaluate(el=>{
      const style=getComputedStyle(el);
      return parseFloat(style.paddingInlineEnd)>=36 && style.backgroundPosition.includes('14px');
    }));
    await page.locator('form.filter input[type=search]').fill('Tomorrow');
    await account.selectOption('person-a');
    await page.waitForURL(url=>url.searchParams.get('account')==='person-a' && url.searchParams.get('q')==='Tomorrow',{timeout:3000});
    assert.equal(await cards.count(),1);
    assert.equal(await cards.first().locator('.history-account').textContent(),'Example <A>');
    assert.ok((await page.locator('.refresh-list').getAttribute('href')).includes('account=person-a'));
    await page.reload();
    assert.equal(await account.inputValue(),'person-a');
    await page.close();
    console.log(lang,width,'passed');
  }
} finally { await browser.close(); }
