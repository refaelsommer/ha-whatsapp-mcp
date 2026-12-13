"""Render the owner-only member picker and policy forms."""
from html import escape
from urllib.parse import urlencode

from dashboard_controls import hidden_input, hidden_inputs, submit_button
from rule_controls import editor, policy_fields, popup
from member_roster import GROUP, PERSON, ROSTER_TRANSPORT_ERRORS


def picker(server,ref,generation,params,tr):
    link = '<a class="open" href="?list=users&amp;add=1">＋ '+tr('dashboard.add')+'</a>'
    rev, items = server.member_directory.default_rules(generation)
    fields = hidden_inputs(dict(account=ref, generation=generation, default_revision=rev, token=server.form_token))
    link = '<div class="member-actions">'+link+popup('member-defaults',tr('dashboard.default_rules'),
        '<form method="post" action="../member-defaults">'+fields+editor(items,tr)+f'{submit_button(tr("dashboard.save_rules"))}</form>',tr)+'</div>'
    if params.get('add') != '1':
        return link
    chat = params.get('chat','')
    query = params.get('q','').strip()
    content = ''
    try:
        if not chat:
            content = (f'<form method="get">{hidden_inputs(dict(list="users", add="1"))}'
                       f'<label>{tr("dashboard.search_chats")}<input name="q" value="{escape(query,quote=True)}" autofocus></label>'
                       f'{submit_button(tr("dashboard.search"))}</form>')
            if query:
                rows = server.member_roster.search(ref, query)
                for jid,label in rows:
                    url = escape('?'+urlencode(dict(list='users',add='1',chat=jid)),quote=True)
                    kind = tr('dashboard.group' if GROUP.fullmatch(jid) else 'dashboard.private_chat')
                    content += f'<a class="account" href="{url}"><strong dir="auto">{escape(label)}</strong> · {kind}</a>'
                if not rows:
                    content += '<p>'+tr('dashboard.no_matches')+'</p>'
        else:
            label,members = server.member_roster.members(ref, chat, server.catalog)
            topics, revision = server.member_directory.chat_topics(generation, chat)
            content = f'<form method="post" action="../add-invoker"><h3 dir="auto">{escape(label)}</h3>'
            content += hidden_inputs(dict(ref=ref, generation=generation, chat=chat, revision=revision, token=server.form_token))
            if len(members)==1:
                jid,person = next(iter(members.items()))
                content += f'<p>{tr("dashboard.private_chat" if PERSON.fullmatch(chat) else "dashboard.member")} · {escape(person)}</p>' + hidden_input('person', jid)
            else:
                options = ''.join(f'<option value="{escape(j,quote=True)}">{escape(n)}</option>' for j,n in sorted(members.items(),key=lambda item:item[1].casefold()))
                content += f'<label>{tr("dashboard.member")}<select required name="person"><option value=""></option>{options}</select></label>'
            content += policy_fields(topics, tr) + f'{submit_button(tr("dashboard.approve"))}</form>'
    except (ValueError, *ROSTER_TRANSPORT_ERRORS):
        content += '<p>'+tr('dashboard.chat_or_roster_unavailable')+'</p>'
    return link+f'<dialog class="member-dialog" aria-labelledby="member-title"><header><h2 id="member-title">{tr("dashboard.authorize_a_user")}</h2><a data-close href="?list=users">{tr("dashboard.close")}</a></header>{content}</dialog>'
