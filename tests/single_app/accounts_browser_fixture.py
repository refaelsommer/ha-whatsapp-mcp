"""Render synthetic dashboard home pages, with no worker or account access."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from account_overview import AccountOverview, AccountRow, page
import chat_permission_views as approvals
from dashboard import THEME
import dashboard_layout
from translation import translate


def render(lang):
    def tr(key, **params):
        return translate(key, lang, **params)

    def navigation(busy):
        lanes = [('dot', 'Test', 'Fixture', 1, 23, 1, 'person-a', 1, 'group')] if busy else []
        with (patch.object(approvals.directory, 'pending_count', return_value=0),
              patch.object(approvals.views, 'authorized_rows', return_value=[]),
              patch.object(approvals.booking_review, 'panel', return_value=(12 if busy else 0, '', set())),
              patch.object(approvals.invocation_queue, 'active_queues', return_value=lanes)):
            return approvals.queue_and_bell(SimpleNamespace(accounts=None), tr)

    def home(rows, *, busy=False, query=''):
        params = {'q': query} if query else {}
        overview = AccountOverview(rows, 3 if query else len(rows), True, 'dot' if busy else 'grok')
        doc = page(overview, params, tr, THEME, 'fixture', 'dashboard.running', navigation(busy))
        return dashboard_layout.render(doc, '/', params, lang, tr, True, 'fixture')[0]

    names = ('Maya', 'Daniel', 'Studio') if lang == 'en' else ('מאיה', 'דניאל', 'Studio')
    rows = tuple(AccountRow('person-' + letter, name, 'Logged in') for letter, name in zip('abc', names))
    mixed = (AccountRow('person-a', 'Family & Friends · משפחה', 'Awaiting QR scan'),
             AccountRow('person-b', 'א' * 64, 'Logged in'),
             AccountRow('person-c', 'Design Studio', 'Health check unavailable'))
    return dict(normal=home(rows), busy=home(mixed, busy=True), empty=home(()),
                filtered=home(rows[2:], query='person-c'), updated=navigation(True))


if __name__ == '__main__':
    print(json.dumps({lang: render(lang) for lang in ('en', 'he')}))
