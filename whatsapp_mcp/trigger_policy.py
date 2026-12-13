"""Shared validation and account-generation scoped trigger decisions."""
import re
import unicodedata

from automation_schema import tool
from translation import translate

TOOL = 'manage_invocation_trigger'
KINDS = {'name': 'names', 'reaction': 'reactions'}
MAX_CHARS = 128
LIMIT = 200
# One emoji sequence, including skin tones, joined emoji, flags and keycaps.
_atom = r'[🀀-🫿⌀-➿⬀-⯿©®™‼⁉]️?[🏻-🏿]?'
_emoji = re.compile(r'(?:[🇦-🇿]{2}|[0-9#*]️?⃣|' + _atom + '(?:‍' + _atom + ')*)')
_lifecycle = {'👀','🤔','✅','❌'}


def schema(common):
    return tool(TOOL, 'Add or remove one account-wide invocation name or reaction only on explicit current owner text. '
                'Use exact accepted start fields and literal requested value. Names require three letters. '
                'One change per invocation. Keep the last name and last configured reaction. Return the localized message including saved lists in the one final reply. For owner decisions use kind=request and value=the exact same-chat approval code. Members cannot call this tool.',
                {**common, 'operation':dict(type='string',enum=['add','remove','approve','decline']),
                 'kind':dict(type='string',enum=[*KINDS,"request"]), 'value':dict(type='string',maxLength=2048)})


def key(kind, value):
    if kind == 'reactions':
        return value.replace('️','')
    return unicodedata.normalize('NFC', ' '.join(value.split()).casefold())


class Declined(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__('trigger.' + reason)


def prepare(kind, raw, current, add, *, batch=False):
    values = [v.strip() for v in raw.split(',')] if batch and kind=='reactions' else [raw.strip()]
    if kind == 'names':
        name = values[0]
        if add and sum(c.isalpha() for c in unicodedata.normalize('NFC',name)) < 3:
            raise Declined('short')
        if not name or len(name)>MAX_CHARS or not name.isprintable() or ',' in name:
            raise Declined('invalid_name')
    elif kind!='reactions' or len(values)>32 or any(
            len(v)>32 or not _emoji.fullmatch(v) or key(kind,v) in _lifecycle for v in values):
        raise Declined('invalid_reaction')
    existing = {key(kind,v):v for v in current}
    keys = {key(kind,v) for v in values}
    if add:
        if len(keys)!=len(values) or keys.intersection(existing):
            raise Declined('duplicate')
        if len(current)+len(values)>LIMIT:
            raise Declined('full')
    else:
        if len(values)!=1 or not keys.issubset(existing):
            raise Declined('missing')
        if len(current)==1:
            raise Declined('last' if kind=='names' else 'last_reaction')
        if values[0] not in current:
            values = [existing[key(kind,values[0])]]
    return values


def result(status, language, reason=None):
    message = translate('trigger.'+status,language)
    if reason:
        message += ' ' + translate('trigger.'+reason,language)
    return dict(status=status,reason=reason,message=message)


def owner_result(db, lists, ref, lang, status, reason=None):
    """Read saved values inside the edit transaction, before worker reload."""
    from chat_payloads import MAX_TEXT_LENGTH
    response = result(status, lang, reason)
    response['names'] = list(lists.values(ref, 'names', db))
    response['reactions'] = list(lists.values(ref, 'reactions', db))
    for field in ('names', 'reactions'):
        values = response[field]
        if not values:
            continue
        line = translate('trigger.' + field, lang, values=', '.join(values))
        if len(response['message']) + len(line) + 1 > MAX_TEXT_LENGTH - 96:
            response['message'] += '\n' + translate('trigger.oversize', lang)
            break
        response['message'] += '\n' + line
    return response


def apply(db, lists, ref, generation, chat, text, names, args, action, verified_event):
    """Apply only during the verified owner lease, in the same transaction."""
    from owner_phone_policy import request_language
    from trigger_requests import command, decide
    language, changed = db.execute('SELECT language,trigger_changed FROM invocation_delivery WHERE action=?',
                                   (action,)).fetchone()
    lang = request_language(text,names,language or 'en')
    operation,kind,value = args['operation'],args['kind'],args['value'].strip()
    try:
        if changed:
            raise Declined('one')
        if operation in ('approve','decline') and kind=='request':
            value = decide(db,lists,ref,generation,chat,operation,value.upper(),command(text,names),verified_event)

        elif operation in ('add','remove') and kind in KINDS:
            # A quoted message, another chat, or a guessed spelling cannot supply the value.
            pattern = (r'\b(?:add|register|enable|include|הוסף|הוסיפי|להוסיף|תוסי[ףפ]י?|הוספת|ותוסיף|והוסף)\b'
                       if operation=='add' else r'\b(?:delete|remove|disable|הסר|הסירי|מחק|מחקי|למחוק|תמחקי?|להסיר|תסירי?)\b')
            request = command(text,names) or text
            if not re.search(pattern,request,re.I) or value.casefold() not in request.casefold():
                raise Declined('explicit')
            lists.change(db,ref,generation,KINDS[kind],value,operation=='add')
        else:
            raise Declined('decision')
        db.execute('UPDATE invocation_delivery SET trigger_changed=1 WHERE action=?', (action,))
        if operation=='decline':
            return owner_result(db, lists, ref, lang, 'declined', 'owner_declined')
        return dict(owner_result(db, lists, ref, lang, 'approved'), value=value)
    except Declined as exc:
        return owner_result(db, lists, ref, lang, 'declined', exc.reason)
