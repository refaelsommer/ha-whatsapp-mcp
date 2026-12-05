"""Invoked by a temporary Go TLS test server; consumes synthetic fixture config."""
from pathlib import Path
import json
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp_gateway'))
from read_policy import Binding, ReadScope, ReadGateway, ReadDenied, utc
from upstream import ReadTransport, AccountHealthTransport, UpstreamError

fixtures=json.load(sys.stdin)
bindings=[]
for account, fixture in fixtures.items():
    health=AccountHealthTransport(fixture['url'],fixture['token'],fixture['ca_pem']).connection_status()
    assert set(health)=={'connected','logged_in','pairing'} and all(type(v) is bool for v in health.values())
    try:AccountHealthTransport(fixture['url'],'w'*32,fixture['ca_pem']).connection_status()
    except UpstreamError:pass
    else:raise AssertionError('Health accepted wrong bearer')
    transport=ReadTransport(fixture['url'],fixture['token'],fixture['ca_pem'])
    identity=transport.resolve(fixture['alias'])
    assert identity=={'jid':fixture['jid'],'name':'Fixture '+account},identity
    bindings.append(Binding(ReadScope(account,fixture['alias'],fixture['jid'],
        '2026-12-04T09:00:00Z','2026-12-04T10:00:00Z','2026-12-04T11:00:00Z',True),transport))
    wrong=ReadTransport(fixture['url'],'w'*32,fixture['ca_pem'])
    try:wrong.resolve(fixture['alias'])
    except UpstreamError:pass
    else:raise AssertionError('Wrong bearer accepted')
    try:transport.resolve('AUTO_FFFFFFFFFFFFFFFFFFFFFFFF')
    except UpstreamError:pass
    else:raise AssertionError('Unknown alias accepted')
gateway=ReadGateway(bindings,clock=lambda:utc('2026-12-04T10:00:00Z'))
for account, fixture in fixtures.items():
    result=gateway.call(account,'approved_chat_messages',{'chat_ref':fixture['alias'],
        'since':'2026-12-04T09:00:00Z','until':'2026-12-04T10:00:00Z'})
    assert [m['id'] for m in result['messages']]==['inside-'+account],result
    assert not result['write_access'] and not result['truncated']
    try:gateway.call(account,'send_message',{'recipient':fixture['alias']})
    except ReadDenied:pass
    else:raise AssertionError('Write accepted')
print('Both account routes passed real Go MCP/TLS health metadata, identity, bounded messages and denial checks.')
