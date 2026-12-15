// Offline Chromium with real dashboard rendering and trigger validation.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const {chromium} = createRequire(import.meta.url)('playwright');
const fixtures = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-B','-c',`
import json
from types import SimpleNamespace as NS
from account_detail import AccountDetail,SIGNAL_TABS,ACCOUNT_TABS,page
from dashboard import THEME
from dashboard_layout import render
from translation import translate
from trigger_policy import prepare
from account_admin import edit_signals
fixtures = {}
for lang in ('en','he'):
    for kind, value in [('names','Example'),('reactions','🔔')]:
        tr=lambda key,**kwargs:translate(key,lang,**kwargs)
        params={'list':kind}
        srv=NS(workers=NS(removable=lambda ref:False),form_token='fixture',
            signal_lists=NS(saved_values=lambda *args:{value:''},
                edit=lambda ref,gen,k,v,add:prepare(k,v,[value],add,batch=True)))
        model=AccountDetail('person-a','Person A','gen','Logged in',SIGNAL_TABS+ACCOUNT_TABS,kind)
        html,_=render(page(srv,model,params,tr,THEME),'/setup/person-a',params,lang,tr,True,'fixture')
        handler=NS(headers={'Accept':'application/json'},tr=tr,server=srv,valid_form=lambda *a:True,
            path='/signals/person-a/'+kind+'/add',reply=lambda *a:a)
        status,body,mime=edit_signals(handler,dict(value=[value],generation=['gen']))
        assert status==400 and mime=='application/json' and json.loads(body)['error']==tr('trigger.duplicate')
        fixtures[lang+kind]=dict(html=html,value=value,error=json.loads(body)['error'])
print(json.dumps(fixtures))
`],{cwd:fileURLToPath(new URL('../../whatsapp_mcp/',import.meta.url)),encoding:'utf8'}));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM});
try {
  for (const [key,f] of Object.entries(fixtures)) for (const width of [360,1280]) {
    const page=await browser.newPage({viewport:{width,height:800}});
    page.setDefaultTimeout(3000);
    let posts=0, gets=0;
    await page.route('**/*',async route=>{
      if (route.request().method()==='POST') {
        posts++;
        if (posts===2) return route.abort();
        return route.fulfill(posts===1 ? {status:400,json:{error:f.error}} : {json:{saved:true}});
      }
      gets++;
      return route.fulfill({contentType:'text/html; charset=utf-8',body:f.html});
    });
    await page.goto('https://fixture.invalid/setup/person-a?list='+key.slice(2));
    await page.locator('[popovertarget=add]:not([popovertargetaction=hide])').first().click();
    const field=page.locator('#add input[name=value]'), error=page.locator('#add [role=alert]');
    await field.fill(f.value);
    await field.press('Enter');
    await error.waitFor();
    assert.equal(await error.innerText(),f.error);
    assert.equal(await field.inputValue(),f.value);
    assert.ok(await field.evaluate(e=>document.activeElement===e));
    assert.ok(await page.locator('#add').evaluate(e=>e.matches(':popover-open') && e.scrollWidth<=e.clientWidth));
    if(process.env.SCREENSHOTS) await page.screenshot({path:process.env.SCREENSHOTS+'/'+key+width+'.png'});
    await field.fill(key.endsWith('names')?'Another':'🎉');
    await error.waitFor({state:'hidden'});
    await field.press('Enter');
    await error.waitFor();
    assert.equal(await error.innerText(),await error.getAttribute('data-failed'));
    assert.equal(gets,1);
    await Promise.all([page.waitForEvent('load'),field.press('Enter')]);
    assert.equal(posts,3);
    assert.equal(gets,2);
    await page.close();
  }
} finally {await browser.close();}
