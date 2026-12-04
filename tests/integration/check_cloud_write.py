"""Synthetic fixtures only; driven by real Go MCP handlers over verified TLS."""
from pathlib import Path
import json
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp_gateway'))
from read_policy import utc
from upstream import WriteTransport, UpstreamError
from write_policy import WriteGrant, WriteBinding, WriteGateway, WriteDenied
from send_ledger import SendLedger

fixtures=json.load(sys.stdin)
with tempfile.TemporaryDirectory() as directory:
    ledger=SendLedger(Path(directory)/'ledger')
    try:
        bindings=[]
        for account, fixture in fixtures.items():
            transport=WriteTransport(fixture['url'],fixture['token'],fixture['ca_pem'])
            query=dict(chat_ref=fixture['alias'],canonical_jid=fixture['jid'],reply_to='quote-'+account)
            expected={'jid':fixture['jid'],'reply_chat_jid':fixture['jid'],
                'reply_id':'quote-'+account,'allow_send':True,'recipient_allowed':True}
            assert transport.preflight(**query)==expected
            for changes in ({'reply_to':'quote-'+('b' if account=='a' else 'a')},
                            {'canonical_jid':'31600000099@s.whatsapp.net'}):
                try: transport.preflight(**dict(query,**changes))
                except UpstreamError: pass
                else: raise AssertionError('Invalid preflight accepted')
            wrong=WriteTransport(fixture['url'],'x'*32,fixture['ca_pem'])
            try: wrong.preflight(**query)
            except UpstreamError: pass
            else: raise AssertionError('Wrong bearer accepted')
            grant=WriteGrant(account,'approval-'+account,fixture['alias'],fixture['jid'],
                '🤖 Fixture '+account,'quote-'+account,'2026-12-04T09:59:00Z',
                '2026-12-04T10:59:00Z',True)
            bindings.append(WriteBinding(grant,transport))
        gateway=WriteGateway(ledger,bindings,clock=lambda:utc('2026-12-04T10:00:00Z'))
        for binding in bindings:
            account=binding.grant.account_id
            args={'approval_id':'approval-'+account,'idempotency_key':'same-key'}
            job=gateway.call(account,'approved_text_send',args)
            result=gateway.execute(account,job['job_id'])
            assert result['state']=='succeeded' and result['message_id']=='OUT1',result
            assert gateway.call(account,'approved_text_send',args)==result
            assert gateway.execute(account,job['job_id'])==result
            other='b' if account=='a' else 'a'
            try: gateway.call(other,'approved_text_status',{'job_id':job['job_id']})
            except WriteDenied: pass
            else: raise AssertionError('Cross-account job access accepted')
    finally:
        ledger.close()
print('Both routes passed verified-TLS preflight, exact quoted send, receipt projection and deduplication.')
