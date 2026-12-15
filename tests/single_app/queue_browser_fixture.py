"""Render fictional records with the production queue renderers, without an HTTP server."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from dashboard import THEME
from dashboard_controls import page_heading
import dashboard_layout
from invocation_queue import QueueCard, QueueMessage, QueuePage
from queue_views import queue_list, queue_messages
from translation import translate


def render(lang):
    def tr(key, **params):
        return translate(key, lang, **params)

    cards = [QueueCard('Grok', 'Person A', 'Community schedule · לוח פעילות', 18, 26, 26,
                       (26, 'fictional', 1)),
             QueueCard('Dot', 'Person B', 'Library', 1, 1, 27, None)]
    listing = '<section class="queue-list">' + queue_list(cards, 'fixture', tr) + '</section>'
    title = tr('dashboard.queues')
    doc = dashboard_layout.document(title, THEME, page_heading(title) + listing,
                                    'account-detail queue-page')
    html, _ = dashboard_layout.render(doc, '/queues', {}, lang, tr, True, 'fixture')
    statuses = ['waiting', 'reserved', 'starting', 'preparing',
                'dispatching', 'uncertain', 'queued', 'processing']
    attack = '<img src=x onerror="window.injected=true"> & </div><script>window.injected=true</script>'
    previews = ['Book club · מועדון קריאה 📚', attack, 'א' * 190, '', 'Time changed\nהשעה השתנתה']
    rows = tuple(QueueMessage(i + 1, ('new', 'edit', 'reaction', 'unknown')[i % 4],
                              statuses[i % len(statuses)], '2026-01-01T09:30:00Z' if i != 3 else '',
                              previews[i] if i < len(previews) else f'Fixture {i + 1}')
                 for i in range(26))

    def page(records, after=None, through=26):
        return queue_messages(QueuePage(records, after, through), tr)

    return dict(html=html, listing=listing, attack=attack, first=page(rows[:25], 25),
                last=page(rows[25:]), empty=page((), through=27))


if __name__ == '__main__':
    print(json.dumps({lang: render(lang) for lang in ('en', 'he')}))
