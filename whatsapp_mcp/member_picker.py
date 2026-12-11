"""Owner-only chat and roster picker for the ingress dashboard."""
from contextlib import closing
from html import escape
from pathlib import Path
from urllib.parse import urlencode
import json
import re
import subprocess
import sys

from runtime_config import worker_uid

PERSON = re.compile(r'[0-9]+@(?:s\.whatsapp\.net|lid)')
GROUP = re.compile(r'[0-9]+(?:-[0-9]+)?@g\.us')


def archive(server, ref, **args):
    uid = worker_uid(ref)
    cmd = [sys.executable,'-I',str(Path(__file__).with_name('named_archive.py').resolve())]
    result = subprocess.run(cmd, cwd=server.workers.storage/ref, user=uid, group=uid, extra_groups=[],
                            capture_output=True, input=json.dumps(args), text=True, timeout=8, check=True)
    return json.loads(result.stdout)


def roster(server, ref, chat):
    if not (GROUP.fullmatch(chat) or PERSON.fullmatch(chat)):
        raise ValueError('Invalid chat')
    identity = archive(server,ref,operation='member_picker_identity',jid=chat)
    if not identity or chat in identity['owners'] or not identity['label']:
        raise ValueError('Chat unavailable')
    label = identity['label']
    if PERSON.fullmatch(chat):
        return label, {chat:label}
    endpoint = server.catalog.endpoints.get(ref) if server.catalog else None
    if endpoint is None or 'group_info' not in endpoint.allowed_tools:
        raise ValueError('Group roster unavailable')
    response = endpoint.call_tool('group_info', {'chat_jid':chat})
    group = response.get('structuredContent',{}).get('group',{})
    if response.get('isError') or group.get('jid') != chat:
        raise ValueError('Group roster unavailable')
    members = {m['jid']:m.get('name') or m['jid'] for m in group.get('members',[])
               if PERSON.fullmatch(m.get('jid','')) and m['jid'] not in identity['owners']}
    if not members:
        raise ValueError('Group roster unavailable')
    return label,members


def confirm_request(server, request, policy):
    # Look up the target server-side; the form may select only the pending request.
    with closing(server.accounts.connect()) as db:
        row = db.execute("""SELECT a.ref,r.chat,r.participant,r.action
            FROM invocation_permission_requests r JOIN accounts a ON a.request_key=r.generation
            WHERE r.id=? AND r.expires>unixepoch() AND a.ref NOT IN (SELECT ref FROM deleting)""",
                         (request,)).fetchone()
    if not row:
        raise ValueError('Request expired')
    ref,chat,person,action = row
    if action == 'grant':
        _,members = roster(server,ref,chat)
        if person not in members:
            raise ValueError('Member unavailable')
    return server.accounts.confirm_participant(request,policy,require_review=True)


def policy_fields(topics, tr, rules=()):
    from member_policy import FLAT, SCOPE
    from rule_controls import editor, hidden
    return hidden('topics',FLAT)+editor(([topics] if topics and topics!=SCOPE else [])+list(rules),tr)


def picker(server,ref,params,tr):
    link = '<a class="open" href="?list=users&amp;add=1">＋ '+tr('Add')+'</a>'
    from member_policy import defaults
    from rule_controls import editor, hidden, popup
    generation = server.accounts.generation(ref)
    with closing(server.accounts.connect()) as db:
        rev,items = defaults(db,generation)
    fields = ''.join(hidden(k,v) for k,v in dict(account=ref,generation=generation,default_revision=rev,token=server.form_token).items())
    link = '<div class="member-actions">'+link+popup('member-defaults',tr('Default Rules'),
        '<form method="post" action="../member-defaults">'+fields+editor(items,tr)+f'<button>{tr("Save rules")}</button></form>',tr)+'</div>'
    if params.get('add') != '1':
        return link
    chat = params.get('chat','')
    query = params.get('q','').strip()
    content = ''
    try:
        if not chat:
            content = ('<form method="get"><input type="hidden" name="list" value="users"><input type="hidden" name="add" value="1">'
                       f'<label>{tr("Search chats")}<input name="q" value="{escape(query,quote=True)}" autofocus></label>'
                       f'<button>{tr("Search")}</button></form>')
            if query:
                rows = archive(server,ref,operation='member_picker_search',query=query)
                for jid,label in rows:
                    url = escape('?'+urlencode(dict(list='users',add='1',chat=jid)),quote=True)
                    kind = tr('Group' if GROUP.fullmatch(jid) else 'Private chat')
                    content += f'<a class="account" href="{url}"><strong dir="auto">{escape(label)}</strong> · {kind}</a>'
                if not rows:
                    content += '<p>'+tr('No matches.')+'</p>'
        else:
            label,members = roster(server,ref,chat)
            generation = server.accounts.generation(ref)
            with closing(server.accounts.connect()) as db:
                topics,revision = db.execute('SELECT topics,revision FROM invocation_topics WHERE generation=? AND chat=?',
                                             (generation,chat)).fetchone() or ('',0)
            content = f'<form method="post" action="../add-invoker"><h3 dir="auto">{escape(label)}</h3>'
            for k,v in dict(ref=ref,generation=generation,chat=chat,revision=str(revision),token=server.form_token).items():
                content += f'<input type="hidden" name="{k}" value="{escape(v,quote=True)}">'
            if len(members)==1:
                jid,person = next(iter(members.items()))
                content += f'<p>{tr("Private chat" if PERSON.fullmatch(chat) else "Member")} · {escape(person)}</p><input type="hidden" name="person" value="{escape(jid,quote=True)}">'
            else:
                options = ''.join(f'<option value="{escape(j,quote=True)}">{escape(n)}</option>' for j,n in sorted(members.items(),key=lambda item:item[1].casefold()))
                content += f'<label>{tr("Member")}<select required name="person"><option value=""></option>{options}</select></label>'
            content += policy_fields(topics, tr) + f'<button>{tr("Approve")}</button></form>'
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError):
        content += '<p>'+tr('Chat or roster unavailable.')+'</p>'
    return link+f'<dialog class="member-dialog" aria-labelledby="member-title"><header><h2 id="member-title">{tr("Authorize a user")}</h2><a data-close href="?list=users">{tr("Close")}</a></header>{content}</dialog>'
