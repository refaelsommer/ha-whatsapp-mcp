"""Shared dashboard controls for viewing and editing member rules."""
import json
from html import escape

from dashboard_controls import hidden_input as hidden
from member_policy import FLAT, SCOPE

def cells(items):
    return '<ol class="policy-cells">'+''.join(f'<li dir="auto">{escape(item)}</li>' for item in items)+'</ol>'

def editor(items,tr):
    def cell(item,existing=True):
        locked = "readonly" if existing else ""
        return (f'<div class="rule-cell"><textarea {locked} aria-label="{tr("dashboard.rule")}" dir="auto" required>{escape(item)}</textarea>'
                f'<button type="button" data-edit>{tr("dashboard.edit")}</button><button type="button" data-remove>{tr("dashboard.delete")}</button></div>')
    return (f'<section data-editor data-confirm="{tr("dashboard.delete_this_rule")}"><strong>{tr("dashboard.allowed_rules_topics")}</strong>'
            f'<button type="button" data-add>{tr("dashboard.add_rule")}</button><template>{cell("",False)}</template>'
            + hidden('rules',json.dumps(items,ensure_ascii=False))
            + '<div data-items>'+''.join(cell(v) for v in items)+'</div></section>')

def policy_fields(topics, tr, rules=()):
    items = ([topics] if topics and topics != SCOPE else []) + list(rules)
    return hidden('topics', FLAT) + editor(items, tr)


def popup(key,title,body,tr, *, secondary=False):
    style = ' class="secondary"' if secondary else ''
    return (f'<button{style} type="button" data-popup="{key}">{escape(title)}</button>'
            f'<dialog class="member-dialog rule-dialog" id="{key}" aria-labelledby="{key}-title">'
            f'<header><h3 id="{key}-title">{escape(title)}</h3><button type="button" data-dismiss>{tr("dashboard.close")}</button></header>{body}</dialog>')
