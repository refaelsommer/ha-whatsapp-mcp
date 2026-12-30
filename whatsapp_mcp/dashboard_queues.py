"""Dispatch administrative queue and booking forms after checking their exact fields."""
import json
import http.client
import re
import sqlite3

import booking_review
import invocation_queue


PATHS = frozenset(('/approve-failed-document', '/cancel-transfer', '/close-booking', '/close-uncertain-invocation', '/resend-trigger', '/empty-queue', '/reset-queue'))
QUEUE_NUMBER = re.compile(r'[0-9]{1,18}')


def update(handler, form):
    server = handler.server
    path = handler.path
    if path == '/approve-failed-document':
        if not handler.valid_form(form, 'account','event_ref','group_name'):
            return handler.reply(403, handler.tr('dashboard.invalid_recovery_request'))
        from request_resume import approve_document
        try:
            approved = approve_document(server.catalog.owner_requests, form['account'][0],
                                        form['event_ref'][0], form['group_name'][0])
        except Exception:
            approved = False
        return handler.reply(200 if approved else 409,json.dumps(dict(approved=approved)), 'application/json')
    if path == '/cancel-transfer':
        if (not handler.valid_form(form, 'transfer', 'confirm') or form['confirm'] != ['yes']
                or not re.fullmatch('[a-f0-9]{32}', form['transfer'][0])):
            return handler.reply(403, handler.tr('dashboard.invalid_queue_form'))
        try:
            cancelled = server.workers.transfer_progress.cancel(server.accounts, form['transfer'][0])
        except (OSError, ValueError, http.client.HTTPException, sqlite3.Error):
            cancelled = False
        return handler.reply(200 if cancelled else 409, json.dumps(dict(cancelled=cancelled)), 'application/json')
    if path == '/close-booking':
        if not handler.valid_form(form, 'lane', 'action', 'stamp'):
            return handler.reply(403, handler.tr('dashboard.invalid_booking_form'))
        try:
            booking_review.close_booking(server.accounts, form['lane'][0], form['action'][0], form['stamp'][0])
        except ValueError:
            return handler.reply(409, handler.tr('dashboard.booking.changed'))
    elif path == '/close-uncertain-invocation':
        if not handler.valid_form(form, 'account', 'event_ref', 'message'):
            return handler.reply(403, handler.tr('dashboard.invalid_recovery_request'))
        try:
            result = invocation_queue.close_uncertain(server.accounts, form['account'][0], form['event_ref'][0],
                form['message'][0], server.recoverable, server.recovery_reaction)
        except ValueError:
            return handler.reply(409, handler.tr('dashboard.queue.recovery_unavailable'))
        except sqlite3.Error:
            return handler.reply(503, handler.tr('dashboard.queue.journal_unavailable'))
        return handler.reply(200, json.dumps(result), 'application/json')
    elif path == '/resend-trigger':
        if (not handler.valid_form(form, 'seq', 'event_ref', 'version')
                or any(not QUEUE_NUMBER.fullmatch(form[k][0]) for k in ('seq', 'version'))):
            return handler.reply(403, handler.tr('dashboard.invalid_queue_form'))
        if not invocation_queue.resend_trigger(server.accounts, int(form['seq'][0]), form['event_ref'][0],
                                               int(form['version'][0])):
            return handler.reply(409, handler.tr('dashboard.this_request_changed_refresh_the_queue'))
    elif path in ('/empty-queue', '/reset-queue'):
        if not handler.valid_form(form, 'through') or not QUEUE_NUMBER.fullmatch(form['through'][0]):
            return handler.reply(403, handler.tr('dashboard.invalid_queue_form'))
        through = int(form['through'][0])
        if path == '/reset-queue':
            try:
                invocation_queue.reset_queue(server.accounts, through, server.recoverable, server.recovery_reaction)
            except ValueError as error:
                message = ('dashboard.queue.dispatch_busy' if str(error) == 'Dispatch in progress'
                           else 'dashboard.queue_needs_reconciliation')
                return handler.reply(409, handler.tr(message))
        else:
            invocation_queue.empty_queue(server.accounts, through)
    else:
        return handler.reply(404, handler.tr('dashboard.unknown_operation'))
    return handler.redirect('queues')
