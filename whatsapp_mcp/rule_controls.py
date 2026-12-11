"""Shared dashboard controls for viewing and editing member rules."""
import json
from html import escape

def hidden(name,value):
    return f'<input type="hidden" name="{name}" value="{escape(str(value),quote=True)}">'

def cells(items):
    return '<ol class="policy-cells">'+''.join(f'<li dir="auto">{escape(item)}</li>' for item in items)+'</ol>'

def editor(items,tr):
    def cell(item,existing=True):
        locked = "readonly" if existing else ""
        return (f'<div class="rule-cell"><textarea {locked} aria-label="{tr("Rule")}" dir="auto" required>{escape(item)}</textarea>'
                f'<button type="button" data-edit>{tr("Edit")}</button><button type="button" data-remove>{tr("Delete")}</button></div>')
    return (f'<section data-editor data-confirm="{tr("Delete this rule?")}"><strong>{tr("Allowed rules/topics")}</strong>'
            f'<button type="button" data-add>{tr("Add rule")}</button><template>{cell("",False)}</template>'
            + hidden('rules',json.dumps(items,ensure_ascii=False))
            + '<div data-items>'+''.join(cell(v) for v in items)+'</div></section>')

def popup(key,title,body,tr):
    return (f'<button type="button" data-popup="{key}">{escape(title)}</button>'
            f'<dialog class="member-dialog rule-dialog" id="{key}" aria-labelledby="{key}-title">'
            f'<header><h3 id="{key}-title">{escape(title)}</h3><button type="button" data-dismiss>{tr("Close")}</button></header>{body}</dialog>')
