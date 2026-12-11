"""Signed, two-stage confirmations for destructive dashboard actions."""
import hmac
from html import escape
import time

from dashboard_controls import hidden_inputs, submit_button

ACCOUNT_DELETE_SECONDS = 10 * 60
BACKUP_DELETE_SECONDS = 5 * 60


def deadline_after(seconds):
    return int(time.time()) + seconds


def sign(secret, key, version, stage, mode, deadline):
    # Preserve the ticket representation issued by previous releases.
    payload = repr((key, version, stage, mode, deadline)).encode()
    return str(deadline) + '.' + hmac.digest(secret.encode(), payload, 'sha256').hex()


def verified_deadline(secret, ticket, key, version, stage, mode):
    try:
        deadline = int(ticket.partition('.')[0])
    except ValueError:
        return None
    expected = sign(secret, key, version, stage, mode, deadline)
    if deadline < time.time() or not hmac.compare_digest(ticket.encode(), expected.encode()):
        return None
    return deadline


def page(theme, title, name, paragraphs, back_url, back_label, form_action, fields, submit_label):
    copy = ''.join(f'<p>{escape(text)}</p>' for text in paragraphs)
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>'
            f'{theme}<main class="detail"><a class="back-button" href="{escape(back_url, quote=True)}">'
            f'{escape(back_label)}</a><section class="panel danger"><h1>{escape(title)}</h1>'
            f'<h2><bdi>{escape(name)}</bdi></h2>{copy}<form method="post" action="{escape(form_action, quote=True)}">{hidden_inputs(fields)}'
            f'{submit_button(submit_label)}</form></section></main></html>')
