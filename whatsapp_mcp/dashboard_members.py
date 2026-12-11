"""Owner dashboard actions for authorized members and their rules."""
from accounts import SLOTS
from dashboard_forms import single_fields
from member_policy import decode
import member_picker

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
        return handler.reply(403, 'Invalid rules request')
    ref = form['account'][0]
    try:
        rules = decode(form)
        if defaults:
            accounts.save_defaults(ref, form['generation'][0], int(form['default_revision'][0]), rules)
        else:
            accounts.save_member_rules(ref, form['grant'][0], int(form['revision'][0]), rules,
                                       (form['topics'][0], int(form['topic_revision'][0])))
    except ValueError:
        return handler.reply(409, handler.tr('Reload and check the current rules before saving.'))
    return handler.redirect(return_to or f'setup/{ref}?list=users&view=approved')


def add(handler, form):
    if not handler.valid_form(form, 'ref', 'generation', 'chat', 'person', 'revision', 'topics', 'rules'):
        return handler.reply(403, 'Invalid approval')
    ref, generation, chat, person = (form[k][0] for k in ('ref','generation','chat','person'))
    accounts = handler.server.accounts
    if ref not in SLOTS or generation != accounts.generation(ref):
        return handler.reply(409, 'Account changed')
    try:
        label, members = member_picker.roster(handler.server, ref, chat)
    except member_picker.ROSTER_TRANSPORT_ERRORS:
        return handler.reply(503, handler.tr('Chat or roster unavailable.'))
    except ValueError:
        return handler.reply(409, handler.tr('Chat or roster unavailable.'))
    if person not in members:
        return handler.reply(409, 'Member unavailable')
    try:
        accounts.approve_member(ref, generation, chat, person, label, members[person],
                                form['topics'][0], int(form['revision'][0]), decode(form))
    except ValueError:
        return handler.reply(409, handler.tr('Check the current member, request and rules before approving.'))
    return handler.redirect(f'setup/{ref}?list=users&view=approved')


def decide(handler, form, return_to):
    confirm = handler.path == '/confirm-invoker'
    has_policy = confirm and single_fields(form, 'token', 'grant', 'topics', 'revision', 'rules')
    fields = ('grant', 'topics', 'revision', 'rules') if has_policy else ('grant',)
    if not handler.valid_form(form, *fields):
        return handler.reply(403, 'Invalid member decision')
    grant = form['grant'][0]
    if confirm:
        try:
            policy = (form['topics'][0], int(form['revision'][0]), decode(form)) if has_policy else None
            member_picker.confirm_request(handler.server, grant, policy)
        except member_picker.ROSTER_TRANSPORT_ERRORS:
            return handler.reply(503, handler.tr('Chat or roster unavailable.'))
        except ValueError:
            return handler.reply(409, handler.tr('Check the current member, request and rules before approving.'))
    elif handler.path == '/decline-invoker':
        if not handler.server.accounts.decline_participant_request(grant):
            return handler.reply(409, handler.tr('This permission request is no longer pending.'))
    elif not handler.server.accounts.revoke_participant(grant):
        return handler.reply(409, handler.tr('This member grant is no longer active.'))
    return handler.redirect(return_to)
