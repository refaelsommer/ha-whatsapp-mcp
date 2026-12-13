"""Owner dashboard actions for authorized members and their rules."""
from accounts import SLOTS
from dashboard_forms import single_fields
from member_policy import decode
from member_roster import ROSTER_TRANSPORT_ERRORS

DECISIONS = frozenset(('/confirm-invoker', '/decline-invoker', '/revoke-invoker'))
PATHS = DECISIONS | {'/member-defaults', '/member-rules', '/add-invoker'}


def update(handler, form, return_to):
    if handler.path in DECISIONS:
        return decide(handler, form, return_to or 'dot?tab=invokers')
    if handler.path == '/add-invoker':
        return add(handler, form)

    accounts = handler.server.accounts
    defaults = handler.path == '/member-defaults'
    fields = ('account', 'generation', 'default_revision', 'rules') if defaults else (
        'account', 'grant', 'revision', 'rules', 'topics', 'topic_revision')
    if not handler.valid_form(form, *fields):
        return handler.reply(403, handler.tr('dashboard.invalid_rules_request'))
    ref = form['account'][0]
    try:
        rules = decode(form)
        if defaults:
            accounts.save_defaults(ref, form['generation'][0], int(form['default_revision'][0]), rules)
        else:
            accounts.save_member_rules(ref, form['grant'][0], int(form['revision'][0]), rules,
                                       (form['topics'][0], int(form['topic_revision'][0])))
    except ValueError:
        return handler.reply(409, handler.tr('dashboard.members.save_conflict'))
    return handler.redirect(return_to or f'setup/{ref}?list=users&view=approved')


def add(handler, form):
    if not handler.valid_form(form, 'ref', 'generation', 'chat', 'person', 'revision', 'topics', 'rules'):
        return handler.reply(403, handler.tr('dashboard.invalid_approval'))
    ref, generation, chat, person = (form[k][0] for k in ('ref','generation','chat','person'))
    accounts = handler.server.accounts
    if ref not in SLOTS or generation != accounts.generation(ref):
        return handler.reply(409, handler.tr('dashboard.account_changed'))
    try:
        label, members = handler.server.member_roster.members(ref, chat, handler.server.catalog)
    except ROSTER_TRANSPORT_ERRORS:
        return handler.reply(503, handler.tr('dashboard.chat_or_roster_unavailable'))
    except ValueError:
        return handler.reply(409, handler.tr('dashboard.chat_or_roster_unavailable'))
    if person not in members:
        return handler.reply(409, handler.tr('dashboard.member_unavailable'))
    try:
        accounts.approve_member(ref, generation, chat, person, label, members[person],
                                form['topics'][0], int(form['revision'][0]), decode(form))
    except ValueError:
        return handler.reply(409, handler.tr('dashboard.members.review_required'))
    return handler.redirect(f'setup/{ref}?list=users&view=approved')


def confirm_request(server, request, policy):
    target = server.member_directory.pending_target(request)
    if target is None:
        raise ValueError('Request expired')
    ref, chat, person, action = target
    if action == 'grant':
        _, members = server.member_roster.members(ref, chat, server.catalog)
        if person not in members:
            raise ValueError('Member unavailable')
    return server.accounts.confirm_participant(request, policy, require_review=True)


def decide(handler, form, return_to):
    confirm = handler.path == '/confirm-invoker'
    has_policy = confirm and single_fields(form, 'token', 'grant', 'topics', 'revision', 'rules')
    fields = ('grant', 'topics', 'revision', 'rules') if has_policy else ('grant',)
    if not handler.valid_form(form, *fields):
        return handler.reply(403, handler.tr('dashboard.invalid_member_decision'))
    grant = form['grant'][0]
    if confirm:
        try:
            policy = (form['topics'][0], int(form['revision'][0]), decode(form)) if has_policy else None
            confirm_request(handler.server, grant, policy)
        except ROSTER_TRANSPORT_ERRORS:
            return handler.reply(503, handler.tr('dashboard.chat_or_roster_unavailable'))
        except ValueError:
            return handler.reply(409, handler.tr('dashboard.members.review_required'))
    elif handler.path == '/decline-invoker':
        if not handler.server.accounts.decline_participant_request(grant):
            return handler.reply(409, handler.tr('dashboard.permissions.no_longer_pending'))
    elif not handler.server.accounts.revoke_participant(grant):
        return handler.reply(409, handler.tr('dashboard.this_member_grant_is_no_longer_active'))
    return handler.redirect(return_to)
