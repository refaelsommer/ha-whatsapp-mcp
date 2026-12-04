"""Render only the disclosure-limited setup report, never its private snapshot."""
from html import escape


def render_html(report):
    matched = report['result'] == 'snapshot_checks_pass'
    cards = []
    for key, name, description in (
        ('person-a', 'Person A', 'Separate WhatsApp account and permissions'),
        ('person-b', 'Person B', 'Separate WhatsApp account and permissions'),
        ('gateway', 'Cloud gateway', 'Connects the account routes to the cloud'),
    ):
        rows = [r for r in report['configuration']['checks'] if r['component'] == key]
        failures = [r for r in rows if r['result'] != 'pass']
        artifact = next(r for r in report['artifacts']['checks'] if r['component'] == key)
        notes = ''.join('<li><strong>'+escape(r['check'].replace('_', ' '))+'</strong><p>'+escape(r['action'])+'</p></li>' for r in failures)
        if not notes:
            notes = '<li>Listed configuration checks match the supplied snapshot.</li>'
        cards.append(f'''<section class="card" aria-labelledby="{key}">
<h2 id="{key}">{name}</h2><p class="muted">{description}</p>
<p class="count">{len(rows)-len(failures)}<span> / {len(rows)} checks</span></p>
<p class="tag {'attention' if failures else 'match'}">{'Review configuration' if failures else 'Snapshot checks pass'}</p>
<p>Artifact: <strong>{escape(artifact['result'])}</strong></p><ul>{notes}</ul></section>''')
    steps = ''.join('<li>'+escape(step)+'</li>' for step in report['remaining_steps'])
    title = 'Snapshot checks pass' if matched else 'Setup needs review'
    bundle = report['artifacts'].get('bundle')
    bundle_label = escape(bundle) if bundle else 'No single reviewed bundle matched'
    return '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>WhatsApp cloud setup</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f7f8;color:#18343d;font:16px/1.55 system-ui,-apple-system,sans-serif}
main{max-width:1160px;margin:auto;padding:48px 28px 28px}header{max-width:760px;margin-bottom:28px}.eyebrow{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#43717c;font-weight:700}
h1{font-size:clamp(30px,5vw,44px);line-height:1.12;letter-spacing:-.03em;margin:10px 0 18px}h2{font-size:21px;line-height:1.3;margin:0 0 8px}
p{margin:0 0 14px}.muted{color:#526c75;font-size:14px}.status,.panel,.card{background:white;border:1px solid #d5e1e5;border-radius:16px;padding:24px}
.status{border-left:5px solid #386c77;margin-bottom:24px}.status.attention{border-left-color:#946115;background:#fffbf2}.status h2{margin-bottom:8px}.status p:last-child{margin:0}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}.card{min-width:0}.count{font-size:34px;font-weight:700;margin:20px 0 8px}.count span{font-size:14px;color:#526c75;font-weight:400}
.tag{display:inline-block;font-size:12px;font-weight:700;border-radius:6px;padding:5px 9px}.tag.match{background:#e7f2ee;color:#245c4b}.tag.attention{background:#fff0cf;color:#735014}
ul{padding-left:18px;font-size:13px;margin:18px 0 0}li{padding-left:3px;margin-bottom:12px}li strong{text-transform:capitalize}li p{margin:4px 0 0;color:#526c75}
.panel{margin-top:22px}.bundle{font-family:ui-monospace,monospace;font-size:14px;overflow-wrap:anywhere;color:#3f616c}ol{padding-left:22px;margin-bottom:0}ol li{padding:4px 0 4px 8px}
footer{margin-top:24px;color:#526c75;font-size:12px}a{color:#235e72;text-underline-offset:3px}a:focus-visible{outline:3px solid #4d91a5;outline-offset:4px}
@media(max-width:760px){main{padding:26px 16px}.grid{grid-template-columns:1fr}.card,.panel,.status{padding:20px}.count{margin-top:12px}}
</style></head><body><main>
<header><p class="eyebrow">One setup · two separate accounts</p><h1>WhatsApp cloud setup</h1>
<p>Review Person A, Person B and the cloud gateway together. This report uses supplied observations; it does not inspect or change Home Assistant.</p></header>
<section class="status '''+('' if matched else 'attention')+'''" aria-labelledby="status"><h2 id="status">'''+title+'''</h2>
<p>Live access is not verified. Installation and rollout approval are not established by this report.</p></section>
<div class="grid">'''+''.join(cards)+'''</div>
<section class="panel"><h2>Reviewed artifact bundle</h2><p class="bundle">'''+bundle_label+'''</p><p>'''+escape(report['artifacts']['action'])+'''</p></section>
<section class="panel"><h2>Before the connection is ready</h2><ol>'''+steps+'''</ol></section>
<footer><p>No credentials, private chat identities or endpoint addresses are included. This page has no scripts, forms or remote assets.</p>
<p><a href="https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/unified-cloud-setup.md" rel="noreferrer">Setup instructions</a> · <a href="https://github.com/refaelsommer/ha-whatsapp-mcp/blob/main/docs/cloud-installation-design.md" rel="noreferrer">Installation and recovery plan</a></p></footer>
</main></body></html>'''
