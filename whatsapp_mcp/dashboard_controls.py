"""Shared accessible HTML controls for ingress pages."""
from html import escape


def search(label, params, tr):
    q = params.get('q','')
    hidden = ''.join(f'<input type="hidden" name="{k}" value="{escape(params[k],quote=True)}">'
                     for k in ('tab','list','view') if k in params)
    return (f'<form role="search" class="filter" method="get">{hidden}<label>{tr(label)}'
            f'<input type="search" name="q" maxlength="160" dir="auto" value="{escape(q,quote=True)}"></label></form>')


def segmented_links(entries):
    return ''.join(
        f'<a href="{escape(url, quote=True)}" aria-current="{str(active).lower()}">{escape(label)}</a>'
        for url, label, active in entries
    )
