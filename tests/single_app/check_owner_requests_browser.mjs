// Offline dashboard checks. All account data and navigation are local fixtures.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const {chromium,webkit} = createRequire(import.meta.url)('playwright');
const fixtures = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B','-c',`
import json
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch
from account_detail import AccountDetail,SIGNAL_TABS,ACCOUNT_TABS,page
import chat_permission_views as views
from dashboard import THEME
from dashboard_layout import render
from translation import translate
srv = NS(form_token='fixture', workers=NS(removable=lambda ref:False),
         accounts=NS(connect=MagicMock(),permission_targets=lambda *args:[]))
params = dict(list='permissions',view='approved')
model = AccountDetail('person-d','Person D','gen','Logged in',SIGNAL_TABS+ACCOUNT_TABS,'permissions')
fixtures = {}
with (patch.object(views.owner_requests,'settings',return_value=dict(cross_chat=True,schedule=False,image_reply=False)),
      patch.object(views,'account_role',return_value='write'),
      patch.object(views.directory,'named_reads',return_value=([],[])),
      patch.object(views.directory,'shared_permissions',return_value=[]),
      patch.object(views.directory,'delegated_permissions',return_value=[]),
      patch.object(views.legacy_permissions,'inventory',return_value={})):
    for lang in ('en','he'):
        tr=lambda key,**kwargs:translate(key,lang,**kwargs)
        doc=page(srv,model,params,tr,THEME)
        fixtures[lang]=render(doc,'/setup/person-d',params,lang,tr,True,'fixture')[0]
print(json.dumps(fixtures))
`],{cwd:fileURLToPath(new URL('../../whatsapp_mcp/',import.meta.url)),encoding:'utf8'}));
const browser=process.env.WEBKIT ? await webkit.launch({executablePath:process.env.WEBKIT_BIN}) : await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const [lang,body] of Object.entries(fixtures)) for (const width of [320,390,1280]) {
    const page=await browser.newPage({viewport:{width,height:800},colorScheme:width===390?'light':'dark'});
    page.setDefaultTimeout(4000);
    await page.route('**/*', route=>route.request().method()==='GET' ?
      route.fulfill({contentType:'text/html; charset=utf-8',body}) : route.abort());
    await page.goto('https://fixture.invalid/setup/person-d?list=permissions&view=approved');
    const switches=page.getByRole('switch');
    assert.equal(await switches.count(),3);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.ok(await page.locator('.scope-switch').evaluateAll(rows=>rows.every(row=>{
      const [text,button]=[...row.children].map(el=>el.getBoundingClientRect());
      return Math.max(button.x-text.right,text.x-button.right)>=12 && button.width>=44 && button.height>=44 &&
        Math.abs(button.y+button.height/2-text.y-text.height/2)<1 && row.scrollWidth<=row.clientWidth;
    })));
    await switches.first().evaluate(el=>el.scrollIntoView({block:'center'}));
    const snap=async suffix=>{
      if(process.env.SCREENSHOTS) await page.screenshot({path:process.env.SCREENSHOTS+'/'+lang+width+suffix+'.png'});
    };
    await snap('');
    for(const [i,key] of ['cross_chat','schedule','image_reply'].entries()) {
      const button=switches.nth(i);
      assert.equal(await button.getAttribute('aria-checked'),i?'false':'true');
      await button.press('Space');
      const dialog=page.getByRole('dialog');
      await dialog.waitFor();
      assert.ok(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth));
      assert.equal(await dialog.locator('input[name=key]').inputValue(),key);
      assert.equal(await dialog.locator('input[name=expected]').inputValue(),i?'0':'1');
      await snap(key);
      await dialog.locator('button[popovertargetaction=hide]').click();
      await dialog.waitFor({state:'hidden'});
    }
    await page.close();
  }
  console.log('Owner request switches and confirmation dialogs passed in EN/HE at 320, 390 and 1280 px.');
} finally {await browser.close();}
