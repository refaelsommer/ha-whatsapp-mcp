"""Fixed-copy gateway route review; accepts no credentials or private options."""


def gateway_page(modes):
    if type(modes) is not dict or set(modes) != {'person-a','person-b'} or any(
            type(value) is not str or value not in ('pilot','direct') for value in modes.values()):
        raise ValueError('Invalid presentation route summary')
    cards=[]
    for key,label in (('person-a','Person A'),('person-b','Person B')):
        route='Pilot tools' if modes[key]=='pilot' else 'Direct MCP route'
        cards.append('<section><h2>'+label+'</h2><p class="label">Configured gateway route</p><p class="route">'+route+
                     '</p><p>Account health: not checked</p><p>Independent cloud acceptance: not verified here</p></section>')
    return ('''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WhatsApp setup review</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f4f7f8;color:#18343d;font:16px/1.55 system-ui,sans-serif}
main{max-width:960px;margin:auto;padding:48px 28px}h1{font-size:clamp(28px,5vw,40px);line-height:1.15;margin:0 0 18px}
h2{margin:0 0 18px;font-size:22px}p{margin:0 0 14px}.intro{max-width:720px}.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;margin:28px 0}
section,.next{background:#fff;border:1px solid #d5e1e5;border-radius:16px;padding:24px;min-width:0}.label{font-size:13px;color:#526c75;margin-bottom:4px}.route{font-size:24px;font-weight:700;margin-bottom:24px}
.next h2{margin-bottom:10px}li{margin:10px 0}footer{font-size:13px;color:#526c75;margin-top:24px}
@media(max-width:620px){main{padding:26px 16px}.grid{grid-template-columns:1fr}section,.next{padding:20px}}
</style></head><body><main><h1>WhatsApp setup review</h1>
<p class="intro">Review both account routes in one place. This page describes the gateway configuration loaded at startup. It does not test WhatsApp access or change your settings.</p>
<div class="grid">'''+''.join(cards)+'''</div><div class="next"><h2>Before using the cloud connection</h2>
<ol><li>Review each account's pairing, recipient permissions and approved tools separately.</li>
<li>Complete the approved cloud tests for Person A and Person B.</li>
<li>Verify invocation, reply and media cleanup while the Mac is disconnected.</li></ol>
<p>Installation and upgrade approval are separate from this review. A configured route does not prove live access.</p></div>
<footer>No credentials, chat identities or endpoint addresses are shown. This view has no installation or permission controls.</footer>
</main></body></html>''').encode('utf-8')
