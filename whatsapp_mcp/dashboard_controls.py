"""Shared accessible HTML controls for ingress pages."""
from html import escape


def hidden_input(name, value):
    return f'<input type="hidden" name="{escape(name, quote=True)}" value="{escape(str(value), quote=True)}">'


def hidden_inputs(fields):
    return ''.join(hidden_input(name, value) for name, value in fields.items())


def post_button(action, label, fields, *, editor_html=''):
    return (f'<form method="post" action="{escape(action, quote=True)}">{hidden_inputs(fields)}{editor_html}'
            f'<button>{escape(label)}</button></form>')


def search(label, params, tr):
    q = params.get('q','')
    hidden = hidden_inputs({k: params[k] for k in ('tab', 'list', 'view') if k in params})
    return (f'<form role="search" class="filter" method="get">{hidden}<label>{tr(label)}'
            f'<input type="search" name="q" maxlength="160" dir="auto" value="{escape(q,quote=True)}"></label></form>')


def segmented_links(entries):
    return ''.join(
        f'<a href="{escape(url, quote=True)}" aria-current="{str(active).lower()}">{escape(label)}</a>'
        for url, label, active in entries
    )
