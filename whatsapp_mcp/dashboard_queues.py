"""Dispatch administrative queue and booking forms after checking their exact fields."""
import json
import re
import sqlite3

import booking_review
import invocation_queue


PATHS = frozenset(('/close-booking', '/close-uncertain-invocation', '/resend-trigger', '/empty-queue', '/reset-queue'))
QUEUE_NUMBER = re.compile(r'[0-9]{1,18}')


def update(handler, form):
    server = handler.server
    path = handler.path
    if path == '/close-booking':
        if not handler.valid_form(form, 'lane', 'action', 'stamp'):
            return handler.reply(403, 'Invalid booking form')
        try:
            booking_review.close_booking(server.accounts, form['lane'][0], form['action'][0], form['stamp'][0])
        except ValueError:
            return handler.reply(409, handler.tr('Booking changed. Refresh before continuing.'))
    elif path == '/close-uncertain-invocation':
        if not handler.valid_form(form, 'account', 'event_ref', 'message'):
            return handler.reply(403, 'Invalid recovery request')
        try:
            result = invocation_queue.close_uncertain(server.accounts, form['account'][0], form['event_ref'][0],
                form['message'][0], server.recoverable, server.recovery_reaction)
        except ValueError:
            return handler.reply(409, handler.tr('This invocation is unavailable for recovery. Check its current status.'))
        except sqlite3.Error:
            return handler.reply(503, handler.tr('The recovery journal is unavailable. Check the invocation status.'))
        return handler.reply(200, json.dumps(result), 'application/json')
    elif path == '/resend-trigger':
        if (not handler.valid_form(form, 'seq', 'event_ref', 'version')
                or any(not QUEUE_NUMBER.fullmatch(form[k][0]) for k in ('seq', 'version'))):
            return handler.reply(403, 'Invalid queue form')
        if not invocation_queue.resend_trigger(server.accounts, int(form['seq'][0]), form['event_ref'][0],
                                               int(form['version'][0])):
            return handler.reply(409, handler.tr('This request changed. Refresh the queue.'))
    elif path in ('/empty-queue', '/reset-queue'):
        if not handler.valid_form(form, 'through') or not QUEUE_NUMBER.fullmatch(form['through'][0]):
            return handler.reply(403, 'Invalid queue form')
        through = int(form['through'][0])
        if path == '/reset-queue':
            try:
                invocation_queue.reset_queue(server.accounts, through, server.recoverable, server.recovery_reaction)
            except ValueError as error:
                message = ('Dispatch in progress. Refresh and try again.' if str(error) == 'Dispatch in progress'
                           else 'Queue needs reconciliation.')
                return handler.reply(409, handler.tr(message))
        else:
            invocation_queue.empty_queue(server.accounts, through)
    else:
        return handler.reply(404, 'Unknown operation')
    return handler.redirect('queues')
