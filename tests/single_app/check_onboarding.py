"""Exercise the admin form and pairing page using disposable worker health."""
from contextlib import closing
from http.client import HTTPConnection
from html import unescape
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock, patch
from urllib.parse import urlencode
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from accounts import Accounts, RetiredAccountRequest
from dashboard import Dashboard
from workers import Workers


class TestDashboard(Dashboard):
    def verify_request(self, request, address):
        return address[0] == '127.0.0.1'


def check_owner_switches(request, filters):
    path = '/owner-request-permission?' + filters
    page_path = '/setup/person-c?list=permissions&' + filters

    def reviewed_settings(expected):
        html = request('GET', page_path)[2]
        forms = re.findall(r'<form[^>]+action="\.\.(/owner-request-permission[^"]*)"[^>]*>(.*?)</form>', html, re.S)
        assert len(forms) == 3 and all(unescape(action) == path for action, _ in forms)
        fields = [dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', body)) for _, body in forms]
        assert {form['key']: form['expected'] for form in fields} == expected
        assert 'Revoke all-chat access' in html
        return {form['key']: form for form in fields}

    state = dict(cross_chat='0', schedule='0', image_reply='0')
    first = reviewed_settings(state)['cross_chat']
    for field, value, code in [('token','wrong',403), ('expected','2',403), ('key','other',403),
                               ('generation','old',409), ('ref','person-d',409)]:
        assert request('POST', path, urlencode({**first, field:value}))[0] == code
    for key in ('cross_chat', 'schedule', 'image_reply', 'cross_chat', 'schedule', 'image_reply'):
        body = urlencode(reviewed_settings(state)[key])
        code, headers, _ = request('POST', path, body)
        assert code == 303 and headers['Location'] == page_path[1:]
        assert request('POST', path, body)[0] == 409
        state[key] = '1' if state[key] == '0' else '0'
    reviewed_settings(state)


with tempfile.TemporaryDirectory() as tmp:
    registry = Accounts(Path(tmp), reserve_legacy=True)
    import chat_permissions
    chat_permissions.initialize(registry)
    server = TestDashboard(('127.0.0.1', 0), registry, Workers(registry, Path(tmp) / 'workers'))
    server.tunnel = None
    thread = Thread(target=server.serve_forever)
    thread.start()
    def request(method, path, body=None, cookie="", headers=None):
        conn = HTTPConnection(*server.server_address, timeout=5)
        try:
            conn.request(method, path, body, {'Content-Type':'application/x-www-form-urlencoded','Cookie':cookie, **(headers or {})})
            with conn.getresponse() as response:
                return response.status, response.headers, response.read().decode()
        finally:
            conn.close()
    try:
        status, headers, page = request('GET', '/?first=open')
        assert status == 200 and 'Add account' in page and headers['Cache-Control'] == 'no-store'
        status, headers, body = request('HEAD', '/?first=open')
        assert status == 200 and int(headers['Content-Length']) > 0 and body == ''
        assert '<bdi>Dot</bdi><small>Default responder</small>' in page
        assert '<details class="add-account" open>' in page
        fields = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]+)"', page))
        assert '<textarea name="display_label"' in page and 'autocomplete="off"' in page
        form = urlencode(dict(fields, display_label='Test & phone'))
        # A closed connection can end a form before the advertised body length.
        import socket
        short = HTTPConnection(*server.server_address, timeout=5)
        try:
            short.request('POST', '/accounts', form, {'Content-Type':'application/x-www-form-urlencoded',
                                                       'Content-Length':str(len(form.encode()) + 20)})
            short.sock.shutdown(socket.SHUT_WR)
            with short.getresponse() as response:
                assert response.status == 400, response.status
            assert registry.list() == []
        finally:
            short.close()
        # Both current and legacy label names work individually. Ambiguous forms must not write.
        for extra in ('&name=Other', '&display_label=Other', '&request=another-request', '&token=other'):
            assert request('POST', '/accounts', form + extra)[0] == 403
            assert registry.list() == []
        legacy_form = urlencode(dict(fields, name='Test & phone'))
        assert request('POST', '/accounts', legacy_form)[0] == 303
        for _ in range(2):
            code, headers, _ = request('POST', '/accounts', form)
            assert code == 303 and headers['Location'] == 'setup/person-c'
        assert registry.list() == [('person-c', 'Test & phone')]
        recovery = urlencode(dict(token=server.form_token, account='person-c', event_ref='1'*32, message='fixture'))
        code, _, detail = request('POST', '/close-uncertain-invocation', recovery)
        assert code == 409 and 'unavailable for recovery' in detail
        import sqlite3
        with patch('invocation_queue.close_uncertain', side_effect=sqlite3.OperationalError):
            code, _, detail = request('POST', '/close-uncertain-invocation', recovery)
            assert code == 503 and 'recovery journal' in detail
        invalid = urlencode(dict(token='שגוי', ref='person-c', generation=registry.generation('person-c'), role='read'))
        assert request('POST', '/account-chat-access', invalid)[0] == 403
        stale = urlencode(dict(token=server.form_token, ref='person-c', generation='old-slot', role='read'))
        assert request('POST', '/account-chat-access', stale)[0] == 409
        for state in ('Worker starting', 'Awaiting QR scan', 'Logged in'):
            with patch.object(server.worker_sessions, 'health', return_value=state):
                code, headers, page = request('GET', '/setup/person-c?v=1')
                assert code == 200 and headers['Cache-Control'] == 'no-store'
                assert 'Test &amp; phone' in page
                assert ('../pair/person-c' in page) == (state == 'Awaiting QR scan')
                assert ('http-equiv="refresh"' in page) == (state != 'Logged in')
        search = '/setup/person-c?list=users&add=1&q=example'
        for bad_rows in (None, ['ab'], [['invalid', 'Duplicate'], ['222@lid', 'Example']],
                         [['222@lid', 'Example'], ['333@lid', None]]):
            with patch.object(server.member_roster, 'archive', return_value=bad_rows):
                code, _, body = request('GET', search)
                assert code == 200 and 'Chat or roster unavailable.' in body
                assert 'chat=222%40lid' not in body
        # A roster transport failure during approval must yield an actionable response.
        member_form = urlencode(dict(ref='person-c', generation=registry.generation('person-c'),
            chat='123@g.us', person='456@lid', revision=0, topics='Public topics',
            rules='Public updates', token=server.form_token))
        with patch.object(server.member_roster, 'members', side_effect=TimeoutError('fixture')):
            code, _, body = request('POST', '/add-invoker', member_form)
            assert (code, body) == (503, 'Chat or roster unavailable.')
            assert registry.invocation_participants() == []
        with patch.object(server.member_roster, 'members', return_value=('Example room', {'456@lid':'Example member'})):
            assert request('POST', '/add-invoker', member_form)[0] == 303
            assert request('POST', '/add-invoker', member_form)[0] == 409
        grant = registry.invocation_participants()[0][0]
        status_path = '/member-invocation-status?' + urlencode(dict(account='person-c', grant=grant))
        assert request('GET', status_path)[::2] == (200, '{"latest": null}')
        assert request('GET', status_path+'&message_id=')[0] == 400
        assert request('GET', status_path+'&message_id=first&message_id=second')[0] == 400
        decision = urlencode(dict(token=server.form_token, grant=grant))
        revoke = '/revoke-invoker?account=person-c&view=approved&q=Example'
        code, headers, _ = request('POST', revoke, decision)
        assert code == 303 and headers['Location'] == 'setup/person-c?list=users&view=approved&q=Example'
        assert request('POST', revoke, decision)[0] == 409
        assert request('GET', status_path)[0] == 404
        assert request('POST', '/decline-invoker?inbox=1', decision)[0] == 409
        assert not registry.invocation_participants()
        # Reusing a slot while the worker is queried must not mix two accounts on one page.
        changing = registry.add('Old label', 'old-generation')
        def replace_slot(ref):
            assert ref == changing
            registry.begin_delete(ref, 'old-generation')
            removing = urlencode(dict(token=server.form_token, request='old-generation', display_label='Old label'))
            assert request('POST', '/accounts', removing)[0] == 409
            registry.finish_delete(ref)
            assert registry.add('Replacement label', 'new-generation') == ref
            return 'Logged in'
        with patch.object(server.worker_sessions, 'health', side_effect=replace_slot):
            code, _, page = request('GET', f'/setup/{changing}?list=users')
            assert code == 409 and 'new-generation' not in page, (code, 'mixed account page')
        with patch.object(server.worker_sessions, 'pairing_qr') as pairing:
            for query in ('generation=old-generation', 'generation=', 'generation=new-generation&generation=old-generation'):
                assert request('GET', f'/pair/{changing}?{query}')[0] == 409
            pairing.assert_not_called()
            from worker_sessions import PairingResponse
            def retire_during_qr(ref):
                registry.begin_delete(ref, 'new-generation')
                return PairingResponse(200, b'discarded image', 'image/png')
            pairing.side_effect = retire_during_qr
            assert request('GET', f'/pair/{changing}?generation=new-generation')[::2] == (409, 'Account changed')
        assert request('GET', f'/setup/{changing}')[0] == 404
        registry.finish_delete(changing)
        # Exercise the real dashboard routes with an injected worker transport.
        assert request('GET', '/pair/person-c')[0] == 503
        child = MagicMock()
        child.token = 'fixture'
        child.process.poll.return_value = None
        conn = MagicMock()
        response = conn.getresponse.return_value.__enter__.return_value
        with patch.dict(server.workers.running, {'person-c': child}), \
                patch.object(server.worker_sessions, 'connection', return_value=conn) as connect:
            response.status = 200
            response.length = None
            response.read.return_value = b'ok'
            assert 'Logged in' in request('GET', '/')[2]
            conn.request.assert_called_with('GET', '/healthz', headers={'Authorization': 'Bearer fixture'})
            response.length = len(b'ok') + 1
            assert 'Health check unavailable' in request('GET', '/')[2]
            response.read.return_value = b'fixture-image'
            response.length = len(b'fixture-image')
            response.headers.get_content_type.return_value = 'image/png'
            code, headers, image = request('GET', '/pair/person-c')
            assert (code, headers['Content-Type'], image) == (200, 'image/png', 'fixture-image')
            assert connect.call_args.args == ('person-c',)
            conn.request.assert_called_with('GET', '/pair', headers={'Authorization': 'Bearer fixture'})
            response.length += 1
            assert request('GET', '/pair/person-c')[0] == 502
            response.length = None
            response.headers.get_content_type.return_value = 'text/html'
            assert request('GET', '/pair/person-c')[0] == 502
            response.status = 503
            assert request('GET', '/pair/person-c')[0] == 503
            conn.request.side_effect = OSError()
            assert request('GET', '/pair/person-c')[0] == 503
            assert conn.close.call_count == 7
        assert 'class="approval-count"' not in request('GET','/')[2]
        binding = ('person-c',registry.generation('person-c'),'CHAT_TEST')
        chat_permissions.request(registry,binding,'Fixture chat',['write'])
        assert 'class="approval-count">1' in request('GET','/')[2]
        other = registry.add('Second account','second-fixture')
        chat_permissions.request(registry,(other,registry.generation(other),'CHAT_OTHER'),'Other account chat',['write'])
        scoped = request('GET','/setup/person-c?list=permissions')[2]
        assert 'Pending (1)' in scoped and 'Fixture chat' in scoped and 'Other account chat' not in scoped
        global_bell = request('GET','/approval-bell')[2]
        assert 'approval-count">2' in global_bell and 'Other account chat' in global_bell and 'Fixture chat' in global_bell
        inbox = request('GET','/approvals')[2]
        assert 'Fixture chat' in inbox and 'action="chat-access-approve"' in inbox
        grant = re.search(r'name="grant" value="([^"]+)"',scoped)[1]
        assert request('POST','/chat-access-approve',urlencode(dict(token=server.form_token,grant=grant)))[0]==303
        assert 'class="approval-count">1' in request('GET','/')[2]
        approved = request('GET','/setup/person-c?list=permissions&view=approved')[2]
        assert 'Approved (1)' in approved and 'Fixture chat' in approved and 'Other account chat' not in approved
        with closing(registry.connect()) as db, db:
            target_key = db.execute("SELECT id FROM shared_chat_permissions WHERE account=?",(other,)).fetchone()[0]
        chat_permissions.decide(registry,target_key,'approve')
        for role,visible in [('read',False),('write',True),('none',False)]:
            registry.set_permission('person-c',other,registry.generation('person-c'),registry.generation(other),role)
            page = request('GET','/setup/person-c?list=permissions&view=approved')[2]
            assert ('Other account chat' in page) == visible
            assert ('Manage in target account' in page) == visible
        chat_permissions.request(registry,(*binding[:2],'CHAT_WIDE'),'Wide fixture',['read'])
        scoped = request('GET','/setup/person-c?list=permissions')[2]
        assert 'Grant read access to all chats' in scoped and '../chat-access-approve-all?' in scoped
        with closing(registry.connect()) as db, db:
            key = db.execute("SELECT id FROM shared_chat_permissions WHERE alias='CHAT_WIDE'").fetchone()[0]
        assert request('POST','/chat-access-approve-all?inbox=1',urlencode(dict(token=server.form_token,grant=key)))[0]==303
        filters = urlencode({'view':'approved','q':'Wide & test'})
        check_owner_switches(request, filters)
        scoped = request('GET','/setup/person-c?list=permissions&'+filters)[2]
        assert 'Revoke all-chat access' in scoped and 'Confirm revocation' in scoped
        forms = re.findall(r'<form[^>]+action="\.\.(/account-chat-access[^"]*)"[^>]*>(.*?)</form>', scoped, re.S)
        path = '/account-chat-access?' + filters
        assert forms and all(unescape(action)==path for action,_ in forms)
        reviewed = [dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', body)) for _,body in forms]
        revoke = next(fields for fields in reviewed if fields['role']=='individual')
        upgrade = next(fields for fields in reviewed if fields['role']=='write')
        code, headers, _ = request('POST',path,urlencode(revoke))
        assert code==303 and headers['Location']=='setup/person-c?list=permissions&'+filters
        assert request('POST',path,urlencode(upgrade))[0]==409
        assert 'Revoke all-chat access' not in request('GET','/setup/person-c?list=permissions')[2]
        # Another admin tab can revoke a delegation while a broader grant is open.
        def delegation_form():
            with patch.object(server.worker_sessions, 'health', return_value='Logged in'):
                html = request('GET', '/setup/person-c?list=permissions&'+filters)[2]
            form = re.search(rf'<form method="post" action="\.\.(/permissions/person-c/{other}[^"]*)"[^>]*>(.*?)</form>', html, re.S)
            assert unescape(form[1]) == route
            return dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', form[2]))
        route = f'/permissions/person-c/{other}?'+filters
        def save_delegation(fields, role):
            status, headers, _ = request('POST', route, urlencode(dict(fields, role=role)))
            if status == 303:
                assert headers['Location'] == '../../setup/person-c?list=permissions&'+filters
            return status
        assert save_delegation(delegation_form(), 'read_all') == 303
        reviewed = delegation_form()
        assert save_delegation(reviewed, 'none') == 303
        assert save_delegation(reviewed, 'write_all') == 409
        assert delegation_form()['expected_role'] == 'none'
        legacy = dict(reviewed)
        del legacy['expected_role']
        assert save_delegation(legacy, 'write_all') == 409
        assert save_delegation(dict(legacy, token='invalid'), 'write_all') == 403
        registry.begin_delete(other,registry.generation(other))
        registry.finish_delete(other)
        assert 'href="dot"' in request('GET','/')[2]
        from responder import settings, publish
        from unittest.mock import Mock
        assert settings(registry) == ('dot','','')
        assert 'href="grok"' in request('GET','/')[2]
        assert 'Shared automation backups' in request('GET','/grok?tab=backups')[2]
        def settings_form(action):
            page = request('GET', '/settings')[2]
            body = re.search(rf'<form action="{action}"[^>]*>(.*?)</form>', page, re.S)[1]
            return dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]*)"', body))
        def configure(**fields):
            return request('POST','/responder',urlencode(dict(settings_form('responder'),**fields)))[0]
        assert configure(mode='grok') == 400
        with patch('responder.post_webhook') as send_check:
            args=dict(settings_form('responder'),mode='grok',url='https://api2.cursor.sh/routine',secret='fixture')
            args['secret']='Authorization: Bearer fixture'
            with patch('responder.post_webhook',side_effect=OSError):
                code, _, failed_page = request('POST', '/responder', urlencode(args))
                assert code == 400 and failed_page.startswith('<!doctype html>') and 'role="alert"' in failed_page
                assert settings(registry)==('dot','','')
            assert request('POST','/responder',urlencode(args))[0]==303
            assert send_check.call_args.args[2]['kind']=='connectivity_check'
            assert send_check.call_args.args[1]=='fixture'
            page=request('GET','/settings')[2]
            assert 'Accepted and active' in page and 'name="secret"' not in page and 'fixture' not in page
            assert configure(mode='grok')==303
            send_check.assert_called_once()
            assert request('POST','/responder-revoke',urlencode(dict(token=server.form_token)))[0]==403
            first_revoke = urlencode(dict(settings_form('responder-revoke'),confirm='yes'))
            assert request('POST','/responder-revoke',first_revoke)[0]==303
            assert settings(registry)==('dot','','')
            args.update(settings_form('responder'))
            args['url']='https://other.cursor.sh/routine'
            status,_,body=request('POST','/responder',urlencode(args))
            assert status==400 and 'Unsupported webhook host' in body and 'fixture' not in body
            args['url']='https://api2.cursor.sh/routine'
            assert request('POST','/responder',urlencode(args))[0]==303
            code, _, detail = request('POST','/responder-revoke',first_revoke,headers={'X-Responder-Panel':'1'})
            assert code==409 and 'Review the current selection' in detail and 'role="alert"' in detail
            assert 'Bearer fixture' not in detail
            assert settings(registry)[0]=='grok'
            assert request('POST','/responder-revoke',urlencode(dict(token=server.form_token,confirm='yes')))[0]==409
            assert configure(mode='dot')==303
            slack=Mock()
            publish(registry,'person-a','DOT-HA-TEST',None,slack)
            slack.assert_called_once()
            assert configure(mode='grok')==303
        assert settings(Accounts(Path(tmp)))[0] == 'grok'
        home = request('GET','/?home=1')[2]
        assert '<bdi>GrokBot</bdi><small>Default responder</small>' in home
        assert '<details class="add-account">' in home and 'Bearer fixture' not in home
        with patch('responder_transport.HTTPSConnection') as connect:
            conn = connect.return_value
            conn.getresponse.return_value.status = 200
            publish(registry,'person-a','DOT-WA-INVOKE A SELF','a'*32,slack)
            import json
            sent = conn.request.call_args
            assert json.loads(sent.kwargs['body'])['event_ref'] == 'a'*32
            assert sent.kwargs['headers']['Authorization'] == 'Bearer fixture'
            conn.getresponse.return_value.status = 403
            try:
                publish(registry,'person-a','DOT-HA-TEST',None,slack)
            except OSError:
                pass
            else:
                raise AssertionError('Rejected webhook accepted')
        slack.assert_called_once()
        import chat_permissions
        chat_permissions.initialize(registry)
        assert 'fixture' not in request('GET','/settings')[2]
        assert configure(mode='dot') == 303
        assert 'Dot automation backups' not in request('GET','/')[2]
        assert 'Test &amp; phone' not in request('GET','/?q=nomatch')[2]
        _, headers, page = request('GET','/dot?lang=he')
        assert 'dir="rtl"' in page and 'היסטוריית פעולות' in page
        cookie = headers['Set-Cookie'].split(';')[0]
        for ingress, expected in [
            ({'X-Forwarded-Prefix':'/api/hassio_ingress/new-route/'}, '/api/hassio_ingress/new-route/'),
            ({'X-Ingress-Path':'/legacy/route'}, '/legacy/route/'),
            ({'X-Forwarded-Prefix':'/current', 'X-Ingress-Path':'/legacy'}, '/current/'),
            ({'X-Forwarded-Prefix':'invalid; Path=/other'}, '/'),
        ]:
            code, response, _ = request('GET', '/settings?lang=he', headers=ingress)
            assert code == 200 and f'; Path={expected};' in response['Set-Cookie']
        assert 'גיבויי אוטומציות משותפים' in request('GET','/dot?tab=backups',cookie=cookie)[2]
        for tab in ('history','backups','invokers','connection'):
            status, _, page = request('GET','/dot?tab=' + tab)
            assert status == 200 and 'href="?tab=connection"' not in page
            assert page.index('Shared tunnel') < page.index('href="?tab=history"')
            assert page.index('Automation library') < page.index('href="?tab=backups"')
        for bot in ('dot','grok'):
            for tab in ('history','backups','invokers','reads'):
                status,_,page=request('GET',f'/{bot}?tab={tab}')
                assert status==200 and f'href="?tab={tab}" aria-current="true"' in page
                assert all(f'href="?tab={key}"' in page for key in ('history','backups','invokers','reads'))
                assert ('Hosted responder connector' in page)==(bot=='grok')
        from automation_library import AutomationLibrary
        server.library = AutomationLibrary(registry,['person-c'])
        with closing(registry.connect()) as db, db:
            db.execute("INSERT INTO dot_automations VALUES ('alpha',1,'{}',?)", ('{"name":"Alpha automation"}',))
            db.execute("INSERT INTO automation_actions VALUES ('alpha','action','reserved','{}')")
            db.execute("UPDATE automation_actions SET state='complete' WHERE key='alpha'")
            db.execute("UPDATE automation_actions SET state='complete' WHERE key='alpha'")
        history = request('GET','/dot?tab=history&q=alpha')[2]
        assert history.count('Alpha automation') == 2 and history.index('complete') < history.index('reserved')
        assert 'Alpha automation' not in request('GET','/dot?tab=history&q=nomatch')[2]
        assert 'Alpha automation' not in request('GET','/dot?tab=backups&q=alpha')[2]
        assert 'Alpha automation' in request('GET','/dot?tab=backups&list=other&q=alpha')[2]
        assert 'Alpha automation' not in request('GET','/dot?tab=backups&q=nomatch')[2]
        def ticket_form(page):
            return dict(re.findall(r'name="(stage|mode|ticket)" value="([^"]+)"', page))

        backup_route = '/backup-delete/alpha?origin=grok'
        assert request('POST', backup_route, urlencode(dict(stage='review', ticket='expired')))[0] == 409
        def final_backup_form():
            code, _, review = request('GET', backup_route)
            assert code == 200
            code, _, final = request('POST', backup_route, urlencode(ticket_form(review)))
            assert code == 200
            return urlencode(ticket_form(final))

        final = final_backup_form()
        with closing(registry.connect()) as db, db:
            db.execute("INSERT INTO invocation_lanes VALUES (':fixture','alpha','person-c',?,'fixture-chat')",
                       (registry.generation('person-c'),))
            db.execute("INSERT INTO automation_actions VALUES (':fixture','child-action','complete','{}')")
        lane_history = request('GET', '/grok?tab=history&q=alpha')[2]
        assert lane_history.count('Alpha automation') == 3 and ':fixture' not in lane_history
        # Work completed in a chat after review. Require the operator to see it before deletion.
        assert request('POST', backup_route, final)[0] == 409
        assert 'Alpha automation' in request('GET', '/grok?tab=backups&list=other')[2]
        final = final_backup_form()
        with closing(registry.connect()) as db, db:
            db.execute("INSERT INTO automation_runtime(key,expires) VALUES(':fixture',unixepoch()+300)")
        assert request('POST', backup_route, final)[0] == 409
        with closing(registry.connect()) as db, db:
            db.execute("UPDATE automation_runtime SET expires=0 WHERE key=':fixture'")
        final = final_backup_form()
        generation = registry.generation('person-c')
        with closing(registry.connect()) as db, db:
            db.execute('''INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline)
                          VALUES('alpha','person-c',?,'fixture-chat','new-source','new-event',unixepoch()+300)''',
                       (generation,))
            db.execute("""INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline)
                          VALUES('another','person-c',?,'fixture-chat','other-source','other-event',unixepoch()+300)""",
                       (generation,))
        for lang, direction in [('en', 'ltr'), ('he', 'rtl')]:
            code, _, full = request('GET', '/queues?lang=' + lang)
            assert code == 200 and full.startswith('<!doctype html>') and f'dir="{direction}"' in full
            status, _, fragment = request('GET', '/queue-list?lang=' + lang)
            assert status == 200 and fragment in full and '<html' not in fragment
            assert fragment.count('action="resend-trigger"') == 2
        assert request('POST', backup_route, final)[0] == 409
        with closing(registry.connect()) as db, db:
            assert db.execute("SELECT count(*) FROM invocation_queue WHERE action='new-source'").fetchone() == (1,)
            db.execute("INSERT INTO automation_actions VALUES(':fixture','new-source','complete','{}')")
        final = final_backup_form()
        with closing(registry.connect()) as db, db:
            db.execute("""INSERT INTO invocation_outbox(job,runtime,state,action)
                          VALUES('test-job',':fixture','processing','new-source')""")
        assert request('POST', backup_route, final)[0] == 409
        with closing(registry.connect()) as db, db:
            db.execute("UPDATE invocation_outbox SET state='sent',receipt='example' WHERE job='test-job'")
        code, headers, _ = request('POST', backup_route, final)
        assert code == 303 and headers['Location'] == '../grok?tab=backups'
        assert request('GET', backup_route)[0] == 404
        with closing(registry.connect()) as db, db:
            assert db.execute("SELECT count(*) FROM invocation_queue WHERE action='other-source'").fetchone() == (1,)
            assert db.execute("SELECT count(*) FROM invocation_queue WHERE responder='alpha'").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM automation_actions WHERE key IN ('alpha',':fixture')").fetchone() == (0,)

        with patch.object(server.worker_sessions, 'health', return_value='Awaiting QR scan'):
            assert 'Danger zone' in request('GET', '/setup/person-c')[2]
            review = request('GET', '/delete/person-c?lang=he')[2]
            assert 'dir="rtl"' in review and 'action="../delete/person-c"' in review
            first = ticket_form(review)
        assert first['mode'] == 'full'
        assert request('POST', '/delete/person-c', urlencode(first) + '&stage=confirm')[0] == 403
        assert request('POST', '/delete/person-c', urlencode(dict(first, ticket='expired')))[0] == 403
        forged = dict(first, stage='confirm')
        assert request('POST', '/delete/person-c', urlencode(forged))[0] == 403
        code, _, page = request('POST', '/delete/person-c', urlencode(first))
        assert code == 200 and 'Final confirmation' in page and len(registry.list()) == 1
        final = ticket_form(page)
        local = server.workers.storage / 'person-c'
        local.mkdir()
        (local / 'archive-fixture').touch()
        with closing(registry.connect()) as writer, writer:
            writer.execute('BEGIN IMMEDIATE')
            with patch.object(registry, 'connect', lambda: sqlite3.connect(registry.database, timeout=0)):
                code, _, detail = request('POST', '/delete/person-c', urlencode(final))
            assert code == 503 and 'Check the current state' in detail
            assert not registry.deleting() and (local / 'archive-fixture').exists()
        assert request('POST', '/delete/person-c', urlencode(final))[0] == 303
        assert not local.exists() and not registry.list()
        # Resubmitting the original Add form must not recreate a deleted account.
        assert request('POST', '/accounts', form)[0] == 409
        assert not registry.list()
        reopened = Accounts(Path(tmp), reserve_legacy=True)
        try:
            reopened.add('Test & phone', fields['request'])
        except RetiredAccountRequest:
            pass
        else:
            raise AssertionError('Retired account creation request accepted after restart')
        fresh_page = request('GET', '/')[2]
        fresh = dict(re.findall(r'type="hidden" name="([^"]+)" value="([^"]+)"', fresh_page))
        assert fresh['request'] != fields['request']
        status, headers, _ = request('POST', '/accounts', urlencode(dict(fresh, display_label='New account')))
        assert status == 303 and headers['Location'] == 'setup/person-c'
        assert request('POST', '/delete/person-c', urlencode(final))[0] == 403
        assert request('GET', '/setup/person-a')[0] == 404
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
