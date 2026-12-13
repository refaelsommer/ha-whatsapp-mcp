"""A public consent page and a separate administrator-only invitation list."""
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
from string import Template

from translation import translate


def panel(service, token, tr):
    def timestamp(seconds):
        return datetime.fromtimestamp(seconds,timezone.utc).strftime('%Y-%m-%d %H:%M')
    rows = []
    for key,account,label,locale,state,created,expires in service.recent():
        period = tr('invite.period',created=timestamp(created),expires=timestamp(expires))
        action = ''
        if state in ('accepted','pending'):
            action = (f'<form action="invite-revoke" method="post"><input type="hidden" name="token" value="{escape(token)}">'
                      f'<input type="hidden" name="invitation" value="{escape(key)}">'
                      f'<button class="danger">{tr("invite.revoke")}</button></form>')
        rows.append(f'<article style="border-top:1px solid #8196a444;padding:16px 0;overflow-wrap:anywhere">'
                    f'<bdi>{escape(account)}</bdi> → <strong><bdi>{escape(label)}</bdi></strong> · {translate("language.native_name",locale)}'
                    f'<p>{tr("invite."+state)}</p><p dir="auto">{escape(period)}</p>{action}</article>')
    content = ''.join(rows) or f'<p>{tr("invite.empty")}</p>'
    return (f'<section class="panel" id="invitations"><h2>{tr("invite.heading")}</h2>'
            f'<p>{tr("invite.admin")}</p>{content}</section>')


class InvitationServer(HTTPServer):
    """Dedicated reverse-proxy upstream. No admin or MCP routes."""
    def __init__(self,address,service):
        self.service = service
        super().__init__(address,InvitationHandler)


class InvitationHandler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self,*args):
        pass

    def do_GET(self):
        if self.path!='/invite':
            self.send_response(404)
            self.end_headers()
            return
        serve(self,self.server.service)

    do_POST = do_GET


def serve(handler,service):
    nonce = secrets.token_hex(16)
    if handler.command=='GET':
        data = document(nonce).encode()
        mime = 'text/html; charset=utf-8'
    else:
        try:
            handler.connection.settimeout(5)
            size = int(handler.headers.get('Content-Length','0'))
            if (not 0<size<=256 or handler.headers.get('Transfer-Encoding') or
                    handler.headers.get_content_type()!='application/json' or
                    handler.headers.get('Origin')!=service.origin):
                raise ValueError
            args = json.loads(handler.rfile.read(size))
            if not isinstance(args,dict) or set(args)!={'code','decision'}:
                raise ValueError
            data = json.dumps(service.respond(**args)).encode()
        except (ValueError,TypeError,OSError,RecursionError):
            handler.send_response(400)
            handler.send_header('Content-Length','0')
            handler.end_headers()
            return
        mime = 'application/json'
    handler.send_response(200)
    handler.send_header('Content-Type',mime)
    handler.send_header('Content-Length',str(len(data)))
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Referrer-Policy','no-referrer')
    handler.send_header('X-Content-Type-Options','nosniff')
    handler.send_header('Content-Security-Policy',
        f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    handler.end_headers()
    handler.wfile.write(data)


def document(nonce):
    keys = ('title pending detail next accept decline accepted accepted_detail declined declined_detail '
            'unavailable unavailable_detail error error_detail remaining').split()
    labels = {lang:{k:translate('invite.'+k,lang) for k in keys} for lang in ('en','he')}
    return PAGE.substitute(nonce=nonce, labels=json.dumps(labels).replace('<',r'\u003c'),
        english=escape(translate('language.native_name','en')),hebrew=escape(translate('language.native_name','he')))


PAGE = Template("""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>WhatsApp MCP</title><style nonce="$nonce">
*{box-sizing:border-box}body{margin:0;background:#edf5f3;color:#102f2c;font:17px/1.5 system-ui}
main{margin:clamp(14px,6vh,68px) auto;padding:0 16px;max-width:570px}
header,nav,.actions{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
header{justify-content:space-between;margin-bottom:22px}nav{gap:4px}
section{background:white;border:1px solid #cfdfda;border-radius:22px;padding:clamp(18px,5vw,34px);box-shadow:0 12px 42px #1232}
h1{font-size:1.65rem;line-height:1.25;margin:0 0 18px}p{margin:14px 0}
button{cursor:pointer;min-height:46px;font:inherit;font-weight:600;border-radius:13px;background:transparent;
border:1px solid #a8c6c0;color:#124d47;padding:10px 15px}
nav button{border:0;font-size:15px}button[aria-pressed=true]{background:#d3eae4}
#accept{color:white;background:#006758;border-color:#006758;flex:1}
#note{font-size:15px;color:#3b605c}#clock{font-variant-numeric:tabular-nums;color:#006758}
.actions{margin-top:24px}button:focus-visible{outline:3px solid #316cdc;outline-offset:3px}
[hidden]{display:none}button:disabled{opacity:.6;cursor:wait}
@media(max-width:390px){.actions button{flex-basis:100%!important}}
</style></head><body><main><header><b dir="ltr">WhatsApp MCP</b>
<nav dir="ltr"><button lang="en">$english</button><button lang="he">$hebrew</button></nav></header>
<section hidden aria-live="polite"><h1></h1><p id="detail"></p><p id="note"></p><p id="clock"></p>
<div class="actions"><button id="accept"></button><button id="decline"></button></div></section></main>
<script nonce="$nonce">
const labels=$labels, one=s=>document.querySelector(s), code=location.hash.slice(1);
let lang, state, deadline, busy=false;
function render(){
 const l=labels[lang||'en'];
 document.documentElement.lang=lang||'en';
 document.documentElement.dir=lang==='he'?'rtl':'ltr';
 document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-pressed',String(b.lang===lang)));
 if(!state)return;
 const pending=state==='pending';
 one('section').hidden=false;
 document.title=one('h1').textContent=pending?l.title:l[state];
 one('#detail').textContent=pending?l.detail:l[state+'_detail'];
 one('#note').textContent=pending?l.next:'';
 one('.actions').hidden=!pending;
 for(const id of ['accept','decline']){
  one('#'+id).textContent=l[id];one('#'+id).disabled=busy;
 }
 one('#clock').hidden=!pending;
 tick();
}
function tick(){
 if(state!=='pending')return;
 const s=Math.ceil((deadline-Date.now())/1000);
 if(s<=0){state='unavailable';render();return}
 one('#clock').textContent=labels[lang].remaining+' · '+Math.floor(s/60)+':'+String(s%60).padStart(2,'0');
}
async function request(decision){
 if(busy)return;
 busy=true;render();
 try{
  const response=await fetch('/invite',{method:'POST',credentials:'omit',redirect:'error',
   headers:{'Content-Type':'application/json'},body:JSON.stringify({code,decision}),signal:AbortSignal.timeout(10000)});
  if(!response.ok)throw Error();
  const data=await response.json();
  lang=lang||data.language||'en';state=data.state;deadline=Date.now()+data.seconds*1000;
 }catch{state='error';lang=lang||'en'}
 busy=false;render();
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{lang=b.lang;render()});
for(const id of ['accept','decline'])one('#'+id).onclick=()=>request(id);
window.addEventListener('hashchange',()=>location.reload());
setInterval(tick,1000);
if(/^[a-f0-9]{64}$$/.test(code))request('read');else{lang='en';state='unavailable';render()}
</script></body></html>""")
