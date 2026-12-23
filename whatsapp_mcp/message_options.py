"""Shared opt-in metadata policy for standing message reads."""
FIELDS = {
    'include_read_receipts': dict(type='boolean', description='Attach observed read_receipts to outgoing messages only. Missing receipts do not establish unread status.'),
    'include_poll_results': dict(type='boolean', description='Attach poll_results to poll messages. Historical votes can be incomplete.'),
}
OPERATIONS = {'include_read_receipts':'message_receipts', 'include_poll_results':'poll_results'}
PAGE_LIMIT = 50


def requested(args):
    if any(type(args[key]) is not bool for key in FIELDS if key in args):
        raise ValueError('Use true or false for include_read_receipts and include_poll_results.')
    return tuple(operation for key, operation in OPERATIONS.items() if args.get(key))


def attach(db, rows, args, *, jid=None):
    if not rows or not requested(args):
        return
    from message_insights import enrich
    if jid:
        for row in rows:
            row['chat_jid'] = jid
    enrich(db, rows, receipts=args.get('include_read_receipts',False), polls=args.get('include_poll_results',False))
    if jid:
        for row in rows:
            row.pop('chat_jid')
