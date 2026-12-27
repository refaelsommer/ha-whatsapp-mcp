"""Server-rendered ingress navigation, language preference and searchable Dot views."""
from datetime import datetime, timezone
from html import escape
from dashboard_controls import dismiss_button, hidden_input as field, hidden_inputs, list_cell, popover_button, post_button, search, segmented_links, submit_button
from urllib.parse import urlencode
from translation import translate
from action_history import ActionHistoryViewModel
from member_policy import FLAT
from runtime_config import CONTEXT_HEALTH_POLL_MS, CONTEXT_POLL_MS, CONTEXT_POLL_TIMEOUT_MS
from rule_controls import cells, editor, popup

def event_time(value, tr):
    try:
        stamp = (datetime.fromtimestamp(value, timezone.utc) if isinstance(value,(float,int))
                 else datetime.fromisoformat(value.replace("Z","+00:00")))
        if stamp.tzinfo is None:
            raise ValueError()
        iso = stamp.astimezone(timezone.utc).isoformat(timespec='seconds')
    except (ValueError, AttributeError, OverflowError, OSError, TypeError):
        return f'<small class="event-time">{tr("dashboard.time_unavailable")}</small>'
    return f'<time class="event-time" datetime="{iso}">{iso}</time>'


def controls(path, params, language):
    def tr(key):
        return translate(key, language)
    route = path.partition('?')[0].strip('/')
    if route != 'settings':
        prefix = '../' * route.count('/')
        return f'<nav class="dashboard-settings"><a class="open settings-entry" href="{prefix}settings"><svg class="settings-icon" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="M19.43 12.98a7.8 7.8 0 0 0 0-1.96l2.11-1.65-2-3.46-2.49 1a7.5 7.5 0 0 0-1.7-.98L15 3.27h-4l-.38 2.66a7.5 7.5 0 0 0-1.69.98l-2.49-1-2 3.46 2.11 1.65a7.8 7.8 0 0 0 0 1.96l-2.11 1.65 2 3.46 2.49-1a7.5 7.5 0 0 0 1.69.98l.38 2.66h4l.35-2.66a7.5 7.5 0 0 0 1.7-.98l2.49 1 2-3.46zM13 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z"/></svg><span>{tr("dashboard.settings")}</span></a></nav>'
    selector = segmented_links([('?' + urlencode(dict(params, lang=code)), translate('language.native_name', code), code == language)
                      for code in ('en', 'he')])
    return f'<nav class="languages segments" aria-label="{tr("dashboard.language")}">{selector}</nav>'


def matches(query, *values):
    return any(query.casefold() in str(value or '').casefold() for value in values)


HISTORY_PREVIEW_CHARS = 240
HISTORY_PREVIEW_LINES = 4


def _history_message(label, text, expand, tr):
    if not text.strip():
        return ''
    body = f'<div dir="auto">{escape(text)}</div>'
    if len(text) > HISTORY_PREVIEW_CHARS or len(text.splitlines()) > HISTORY_PREVIEW_LINES:
        preview = ' '.join(text.split())
        if len(preview) > HISTORY_PREVIEW_CHARS:
            preview = preview[:HISTORY_PREVIEW_CHARS].rstrip() + '…'
        body = (f'<div class="message-preview" dir="auto">{escape(preview)}</div>'
                f'<details class="message-detail"><summary><span>{escape(expand)}</span>'
                f'<span>{escape(tr("dashboard.actions.collapse"))}</span></summary>{body}</details>')
    return f'<div><dt>{escape(label)}</dt><dd>{body}</dd></div>'


def _history_exchange(entry, tr):
    request = _history_message(tr('dashboard.actions.request'), entry.request, tr('dashboard.actions.full_request'), tr)
    reply = _history_message(tr('dashboard.actions.reply'), entry.reply, tr('dashboard.actions.full_reply'), tr)
    return f'<dl class="history-exchange">{request}{reply}</dl>' if request or reply else ''


def _history_identity(entry, tr):
    executor = entry.executor if entry.executor in ('dot', 'grok') else 'unknown'
    label = tr('dashboard.actions.bot_' + executor)
    owner = f'<bdi class="history-account">{escape(entry.account_name)}</bdi>' if entry.account_name else ''
    return (f'<div class="history-identity"><bdi class="history-bot" data-bot="{executor}">{escape(label)}</bdi>{owner}'
            f'<bdi class="ref">{escape(entry.key)}</bdi></div>')


def history(server, params, tr):
    account = params.get('account','')
    model = ActionHistoryViewModel.load(server.action_history, bool(getattr(server,'library',None)),
                                        params.get('q',''), tr, account)
    if not model.show_search:
        return f'<p>{tr(model.message)}</p>'
    choices = [('',tr('dashboard.all_accounts')), *server.accounts.list(),
               ('unknown',tr('dashboard.actions.account_unknown'))]
    if account not in dict(choices):
        choices.append((account,tr('dashboard.actions.account_unavailable')))
    options = ''.join(f'<option value="{escape(ref)}"{" selected" if account == ref else ""}>{escape(name)}</option>'
                      for ref,name in choices)
    selector = (f'<label>{escape(tr("dashboard.actions.account"))}'
                f'<select name="account">{options}</select></label>')
    items = ''.join(list_cell(entry.name, details_html=_history_identity(entry, tr),
                              status_html=f'<span class="state">{escape(tr(entry.state))}</span>',
                              actions_html=f'<time class="history-time" dir="ltr">{escape(str(entry.stamp))}</time>',
                              footer_html=_history_exchange(entry, tr))
                    for entry in model.entries)
    return (f'<section class="panel"><h2>{tr("dashboard.action_history")}</h2><p>{tr("dashboard.actions.description")}</p>'
            + search('dashboard.search_actions',params,tr,filters_html=selector) + (items or '<p>'+tr(model.message)+'</p>')+'</section>')

def invocation_people(server, params, tr):
    query = params.get('q','')
    rows = (authorized_rows(server,tr,root=True,query=query)
            + authorized_rows(server,tr,pending=False,root=True,query=query))
    empty = 'dashboard.no_matches' if query else 'dashboard.no_group_invocation_permissions'
    return search('dashboard.search_people_or_groups',params,tr) + (''.join(rows) or f'<p>{tr(empty)}</p>')


def authorized_rows(server, tr, ref=None, pending=True, inbox=False, root=False, query=''):
    from rule_controls import policy_fields
    cards = []
    for row in server.member_directory.list(ref, pending):
        if not matches(query,row.account_label,row.chat,row.person):
            continue
        target = '' if root else '?inbox=1' if inbox else f'?account={row.account}&view={"pending" if pending else "approved"}'
        prefix = '' if inbox or root else '../'
        choices = [('confirm-invoker','dashboard.approve' if row.operation=='grant' else 'dashboard.confirm_revocation'),
                   ('decline-invoker','dashboard.decline')] if pending else [('revoke-invoker','dashboard.revoke_access')]
        grant_fields = dict(grant=row.key, token=server.form_token)
        forms = []
        for route, title in choices:
            fields = grant_fields
            policy_editor = ''
            if pending and row.operation == 'grant' and route == 'confirm-invoker':
                fields = dict(grant_fields, revision=row.topic_revision)
                policy_editor = policy_fields(row.topics, tr)
            forms.append(post_button(prefix + route + target, tr(title), fields, editor_html=policy_editor))
        context = tr('dashboard.group')+f' · <bdi>{escape(row.chat)}</bdi>' if row.jid.endswith('@g.us') else tr('dashboard.private_chat')
        if pending:
            cards.append(f'<article class="panel"><strong dir="auto">{escape(row.person)}</strong>{event_time(row.created,tr) if inbox else ""}<p>{context} · {escape(row.account_label)}</p>'+''.join(forms)+'</article>')
            continue
        view=popup('view-'+row.key,tr('dashboard.view_rules'),f'<h4>{tr("dashboard.default_rules")}</h4>'+cells(row.defaults)+f'<h4>{tr("dashboard.allowed_rules_topics")}</h4>'+cells(row.allowed),tr,secondary=True)
        fields=hidden_inputs(grant_fields)+field('topics',FLAT)+field('account',row.account)+field('revision',row.rule_revision)+field('topic_revision',row.topic_revision)
        edit=popup('edit-'+row.key,tr('dashboard.edit_rules'),f'<form method="post" action="{prefix}member-rules">'+fields+editor(row.allowed,tr)+f'{submit_button(tr("dashboard.save_rules"))}</form>'+''.join(forms),tr)
        cards.append(list_cell(row.person, details_html=f'<small>{context} · <bdi>{escape(row.account_label)}</bdi></small>',
                               actions_html=view+edit))
    return cards


def list_navigation(route, params, nonce):
    """Restore only read-only dashboard locations when HA rebuilds the ingress iframe."""
    import json
    query = urlencode(params)
    current = route + ('?' + query if query else '')
    encoded = json.dumps(current)  # Query values have already been URL-encoded.
    return rf"""<script nonce="{nonce}">
    (() => {{
      try {{
        const key = 'whatsapp-mcp.dashboard.location';
        const current = {encoded};
        const saved = sessionStorage.getItem(key);
        if (!current && !location.search && saved &&
            /^(?:dot|grok|settings|queues|approvals|setup\/person-[a-j])?(?:\?.*)?$/.test(saved)) {{
          const target = new URL(saved, location.href);
          const root = new URL('./', location.href);
          if (target.origin === root.origin && target.pathname.startsWith(root.pathname) &&
              /^(dot|grok|settings|queues|approvals|setup\/person-[a-j])?$/.test(target.pathname.slice(root.pathname.length))) {{
            sessionStorage.removeItem(key);
            location.replace(target.href);
            return;
          }}
        }}
        sessionStorage.setItem(key, current);
        const scrollKey = key + '.revocation-scroll';
        const savedScroll = JSON.parse(sessionStorage.getItem(scrollKey) || 'null');
        sessionStorage.removeItem(scrollKey);
        const listIdentity = () => {{
          const u = new URL(location.href);
          return [u.pathname, u.searchParams.get('list'), u.searchParams.get('tab'),
                  u.searchParams.get('view') || 'pending', u.searchParams.get('q') || ''].join('|');
        }};
        if (savedScroll && savedScroll.list === listIdentity()) {{
          requestAnimationFrame(() => window.scrollTo(0,savedScroll.y));
        }}
        document.addEventListener('submit', event => {{
          const form = event.target;
          if (form.method !== 'post') return;
          const action = new URL(form.action).pathname.split('/').pop();
          if (form.hasAttribute('data-restore-list-scroll') ||
              ['account-chat-access','owner-request-permission','chat-access-revoke','chat-access-revoke-policy','named-read-revoke','named-read-stop','revoke-invoker'].includes(action))
            sessionStorage.setItem(scrollKey, JSON.stringify({{list:listIdentity(),y:window.scrollY}}));
        }});

      }} catch {{ /* Storage may be disabled in embedded browsers. */ }}
    }})();
    </script>""" + f'<script nonce="{nonce}">' + LIVE_SEARCH + '</script>'

SIGNAL_FORMS = """
document.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.matches('.signal-panel [popover] form[method="post"]')) return;
  event.preventDefault();
  if (form.hasAttribute('aria-busy')) return;
  const note = form.querySelector('.form-failure');
  const field = form.querySelector('input[name=value]:not([type=hidden])');
  const submit = event.submitter;
  form.setAttribute('aria-busy','true');
  note.hidden = true;
  if (submit) submit.disabled = true;
  try {
    const response = await fetch(form.action, {
      method:'POST', body:new URLSearchParams(new FormData(form)),
      headers:{Accept:'application/json'}, redirect:'error', signal:AbortSignal.timeout(15000)
    });
    const result = await response.json();
    if (response.ok && result.saved === true) {
      location.reload();
      return;
    }
    note.textContent = typeof result.error === 'string' && result.error || note.dataset.failed;
  } catch {
    note.textContent = note.dataset.failed;
  } finally {
    form.removeAttribute('aria-busy');
    if (submit) submit.disabled = false;
  }
  if (!form.isConnected) return;
  note.hidden = false;
  if (field) {
    field.setAttribute('aria-invalid','true');
    field.focus();
    field.select();
    field.addEventListener('input', () => {
      field.removeAttribute('aria-invalid');
      note.hidden = true;
    }, {once:true});
  } else note.focus();
});
"""

LIVE_SEARCH = """
(() => {
  const form = document.querySelector('form.filter');
  if (!form) return;
  const field = form.elements.q;
  let timer, active;
  async function filter(background = false) {
    const controller = new AbortController();
    active = controller;
    const url = new URL(location.href);
    url.search = new URLSearchParams(new FormData(form));
    if (!field.value) url.searchParams.delete('q');
    try {
      const response = await fetch(url, {signal: controller.signal});
      if (!response.ok) throw new Error('List unavailable');
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = page.querySelector('form.filter');
      if (!next) throw new Error('List unavailable');
      if (controller.signal.aborted) return;
      if (form.closest('.signal-panel')?.querySelector(':popover-open')) return;
      // Keep the focused search input and keyboard while replacing its results.
      const results = document.createDocumentFragment();
      while (next.nextElementSibling && next.nextElementSibling.tagName !== 'SCRIPT')
        results.append(next.nextElementSibling);
      while (form.nextElementSibling && form.nextElementSibling.tagName !== 'SCRIPT')
        form.nextElementSibling.remove();
      form.after(results);
      for (const selector of ['.languages', '.refresh-list', 'nav.segments:not(.languages)']) {
        const updated = page.querySelectorAll(selector);
        document.querySelectorAll(selector).forEach((node, i) => {
          if (updated[i]) node.replaceWith(updated[i].cloneNode(true));
        });
      }
      history.replaceState(null, '', url);
      try {
        const path = url.pathname;
        const route = path.endsWith('/') ? '' : path.split('/').slice(path.includes('/setup/') ? -2 : -1).join('/');
        sessionStorage.setItem('whatsapp-mcp.dashboard.location', route + url.search);
      } catch { /* Embedded storage can be disabled. */ }
    } catch (error) {
      if (!background && !controller.signal.aborted) location.assign(url);
    }
  }
  function schedule() {
    active?.abort();
    clearTimeout(timer);
    timer = setTimeout(filter, 180);
  }
  if (form.closest('.permission-browser')) {
    const refresh = () => {
      if (!document.hidden && !document.querySelector(':popover-open') && !form.parentElement.contains(document.activeElement?.closest('button,summary'))) {
        active?.abort();
        filter(true);
      }
    };
    setInterval(refresh, 5000);
    document.addEventListener('visibilitychange', refresh);
  }
  field.addEventListener('input', event => { if (!event.isComposing) schedule(); });
  field.addEventListener('compositionend', schedule);
  form.querySelectorAll('select').forEach(control => control.addEventListener('change', schedule));
  form.addEventListener('submit', event => { event.preventDefault(); schedule(); });
})();
"""

def permission_heading(label, account, permission, action, key, token, tr):
    popup = action + '-' + key
    popup_id = escape(popup, quote=True)
    return (f'<div class="listhead permission-heading"><h2 dir="auto">{escape(label)}</h2>'
            f'{popover_button(popup, tr("dashboard.revoke"), "remove")}</div>'
            f'<div popover id="{popup_id}" role="dialog" aria-labelledby="{popup_id}-title">'
            f'<h2 id="{popup_id}-title">{tr("dashboard.revoke_this_permission")}</h2>'
            f'<p><bdi>{escape(account)}</bdi> · <bdi>{escape(label)}</bdi> · <bdi>{escape(permission)}</bdi></p>'
            f'<form method="post" action="{escape(action)}"><input type="hidden" name="grant" value="{escape(key)}">'
            f'<input type="hidden" name="token" value="{escape(token)}"><div class="actions">'
            f'{dismiss_button(popup, tr("dashboard.cancel"))}'
            f'{submit_button(tr("dashboard.confirm_revocation"), "remove")}</div></form></div>')

RESPONDER_FORM = """
document.addEventListener('input',event=>{
  if(event.target.id==='backup-hours') event.target.form.querySelector('.save-feedback').textContent='';
});
function updateSwitchButton(form) {
  const dialog=form.querySelector('#switch-confirm');
  if (dialog) form.querySelector('[data-popup="switch-confirm"]').disabled=form.elements.mode.value!==dialog.dataset.target;
}
document.addEventListener('change',event=>{
  if (event.target.matches('.bot-choice input')) updateSwitchButton(event.target.form);
});
function renderSync() {
  const panel=document.querySelector('#responder-settings');
  if (!panel?.dataset.sync) return;
  updateSwitchButton(panel.querySelector('.responder-form'));
  const locked=panel.dataset.locked==='1';
  document.querySelectorAll('#assignments form :is(select,button)').forEach(el=>el.disabled=locked);
  refreshDatabase(panel);
  localizeTimes(panel);
}
function localizeTimes(panel) {
  panel.querySelectorAll('time[datetime]').forEach(el=>{
    el.dir=document.documentElement.dir;
    el.textContent=new Intl.DateTimeFormat(document.documentElement.lang || undefined,
      {dateStyle:'medium',timeStyle:'medium',timeZone:'Asia/Jerusalem'}).format(new Date(el.dateTime));
  });
}
async function refreshDatabase(panel) {
  const live=panel?.querySelector('.db-live');
  if (!live || !panel.open || document.hidden || live.dataset.loading ||
      performance.now() < Number(live.dataset.due || 0)) return;
  live.dataset.loading='1';
  try {
    const response=await fetch('context-health',{cache:'no-store',signal:AbortSignal.timeout(__TIMEOUT__)});
    if (!response.ok) throw new Error();
    const next=new DOMParser().parseFromString(await response.text(),'text/html').querySelector('.db-report');
    if (!next) throw new Error();
    localizeTimes(next);
    live.replaceChildren(next);
  } catch {
    const warning=document.createElement('div');
    warning.className='db-state';
    warning.dataset.state='error';
    warning.textContent=live.dataset.error;
    live.replaceChildren(warning);
  } finally {
    delete live.dataset.loading;
    live.dataset.due=String(performance.now()+__HEALTH__);
  }
}
function resumeDatabase() {
  const panel=document.querySelector('#responder-settings');
  const live=panel?.querySelector('.db-live');
  if (live && panel.open && !document.hidden) {
    delete live.dataset.due;
    refreshDatabase(panel);
  }
}
document.addEventListener('visibilitychange',resumeDatabase);
document.addEventListener('toggle',e=>{
  if (e.target.id==='responder-settings') resumeDatabase();
},true);
async function pollSync(){
  const panel=document.querySelector('#responder-settings');
  if (!panel?.dataset.sync) return;
  try {
    if (document.hidden || panel.hasAttribute('aria-busy')) return;
    refreshDatabase(panel);
    const res=await fetch('context-status',{cache:'no-store',headers:{'X-Sync-Stamp':panel.dataset.sync},
      signal:AbortSignal.timeout(__TIMEOUT__)});
    if (res.status===204) return;
    if (!res.ok) return;
    const next=new DOMParser().parseFromString(await res.text(),'text/html').querySelector('#responder-settings');
    if (!next || !panel.isConnected || panel.hasAttribute('aria-busy') || next.dataset.sync===panel.dataset.sync) return;
    if (next.dataset.phase==='complete') { location.reload(); return; }
    if (panel.dataset.phase===next.dataset.phase && panel.dataset.sync.split('.')[0]===next.dataset.sync.split('.')[0]) {
      panel.querySelector('.sync-progress')?.replaceWith(next.querySelector('.sync-progress'));
      panel.querySelector('.sync-updated')?.replaceWith(next.querySelector('.sync-updated'));
      panel.dataset.sync=next.dataset.sync;
      renderSync();
    } else {
      next.open=true;
      panel.replaceWith(next);
      renderSync();
    }
  } catch {} finally { setTimeout(pollSync,__POLL__); }
}
renderSync();
setTimeout(pollSync,__POLL__);

async function snapshotAction(form, panel, tools) {
  const notice=tools.querySelector('.snapshot-notice');
  const button=form.querySelector('button[type=submit],button:not([type])');
  const action=form.getAttribute('action');
  const dialog=form.closest('dialog');
  const data=new URLSearchParams(new FormData(form));
  panel.setAttribute('aria-busy','true');
  notice.textContent='';
  delete notice.dataset.error;
  if (dialog) dialog.close();
  button.disabled=true;
  try {
    const response=await fetch(form.action,{method:'POST',body:data});
    if (!response.ok) {
      if (response.status===409 && tools.dataset.failed) {
        notice.dataset.error='1';
        notice.textContent=tools.dataset.failed;
        return;
      }
      throw new Error();
    }
    const text=await response.text();
    if (action==='context-alert-test') {
      if (!response.headers.get('content-type')?.startsWith('text/plain')) throw new Error();
      notice.textContent=text;
      return;
    }
    const doc=new DOMParser().parseFromString(text,'text/html');
    if (action==='context-preview') {
      const review=doc.querySelector('.restore-review');
      if (!review) throw new Error();
      localizeTimes(review);
      tools.append(review);
      review.addEventListener('close',()=>review.remove(),{once:true});
      review.showModal();
      return;
    }
    const fresh=doc.querySelector('.snapshot-tools');
    if (!fresh) throw new Error();
    localizeTimes(fresh);
    tools.replaceWith(fresh);
    if (action==='context-restore') resumeDatabase();
  } catch {
    notice.dataset.error='1';
    notice.textContent=tools.dataset.error;
  } finally {
    panel.removeAttribute('aria-busy');
    button.disabled=false;
  }
}
document.addEventListener('submit', async event => {
  const form = event.target;
  const panel = form.closest('#responder-settings');
  if (!panel) return;
  event.preventDefault();
  if (panel.hasAttribute('aria-busy')) return;
  const tools=form.closest('.snapshot-tools,.alert-tools');
  if (tools) return snapshotAction(form,panel,tools);
  const dialog=form.querySelector('dialog.switch-confirm');
  if (dialog) {
    if (!dialog.open || !dialog.contains(event.submitter)) return;
    if (dialog.dataset.target && form.elements.mode.value!==dialog.dataset.target) return;
    dialog.close();
  }
  panel.setAttribute('aria-busy','true');
  try {
    const body = new URLSearchParams(new FormData(form,event.submitter));
    const response = await fetch(form.action,{method:'POST',body,headers:{'X-Responder-Panel':'1'}});
    const doc = new DOMParser().parseFromString(await response.text(),'text/html');
    if (form.matches('.backup-schedule')) {
      const fresh = doc.querySelector('.backup-schedule');
      if (!response.ok || !fresh || fresh.elements.hours.value !== String(Number(body.get('hours')))) throw new Error();
      form.replaceWith(fresh);
      const note = fresh.querySelector('.save-feedback');
      note.textContent = note.dataset.saved;
      fresh.querySelector('button').focus({preventScroll:true});
      return;
    }
    const next = doc.querySelector('#responder-settings');
    if (!next) throw new Error();
    next.open = true;
    panel.replaceWith(next);
    renderSync();
    const assignments = document.querySelector('#assignments');
    const freshAssignments = doc.querySelector('#assignments');
    if (assignments && freshAssignments) {
      freshAssignments.open = assignments.open;
      assignments.replaceWith(freshAssignments);
    }
    if (form.getAttribute('action')==='context-backup') return;
    if (response.ok && document.querySelector('#assignments')) { location.assign('settings?responder=open#responder-settings'); return; }
    next.querySelector('summary').focus({preventScroll:true});
  } catch {
    const note = form.querySelector('.save-feedback');
    if (note) note.textContent = note.dataset.failed;
    else location.reload();
  } finally {
    panel.removeAttribute('aria-busy');
  }
});
""".replace("__HEALTH__",str(CONTEXT_HEALTH_POLL_MS)).replace("__POLL__",str(CONTEXT_POLL_MS)).replace("__TIMEOUT__",str(CONTEXT_POLL_TIMEOUT_MS))

# Refresh the global badge while the dashboard is visible and the list on open.
MEMBER_DIALOG = """
document.addEventListener('click', e => {
  const b=e.target.closest('button');
  if (!b) return;
  if (b.dataset.popup) document.getElementById(b.dataset.popup)?.showModal();
  if (b.hasAttribute('data-dismiss')) b.closest('dialog').close();
  const box=b.closest('[data-editor]');
  if (!box) return;
  if (b.hasAttribute('data-add')) {
    const items=box.querySelector('[data-items]');
    items.append(box.querySelector('template').content.cloneNode(true));
    items.lastElementChild.querySelector('textarea').focus();
  }
  if (b.hasAttribute('data-edit')) {
    const input=b.closest('.rule-cell').querySelector('textarea');
    input.readOnly=false; input.focus();
  }
  if (b.hasAttribute('data-remove') && confirm(box.dataset.confirm)) b.closest('.rule-cell').remove();
});
document.addEventListener('submit', e => {
  const box=e.target.querySelector('[data-editor]');
  if(box) box.querySelector('[name=rules]').value=JSON.stringify(Array.from(box.querySelectorAll('[data-items] textarea'), t=>t.value.trim()));
});
const memberDialog = document.querySelector('dialog.member-dialog:not(.rule-dialog)');
if (memberDialog && !memberDialog.classList.contains('rule-dialog')) {
  memberDialog.showModal();
  memberDialog.addEventListener('cancel', () => {
    location.assign(memberDialog.querySelector('[data-close]').href);
  });
}
"""

EVENT_TIMES = """
function formatEventTimes(root) {
  const lang = document.documentElement.lang;
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate()-1);
  for (const el of root.querySelectorAll('time.event-time')) {
    const date = new Date(el.dateTime);
    const age = now - date;
    const clock = date.toLocaleTimeString(lang,{hour:'2-digit',minute:'2-digit'});
    const full = date.toLocaleString(lang,{dateStyle:'full',timeStyle:'short'});
    const day = date.toDateString();
    if (age >= 0 && age < 60000) el.textContent = document.querySelector('main').dataset.now;
    else if (day === now.toDateString()) el.textContent = clock;
    else if (day === yesterday.toDateString()) el.textContent = document.querySelector('main').dataset.yesterday + ' · ' + clock;
    else el.textContent = date.toLocaleDateString(lang,{day:'numeric',month:'short',
      year:date.getFullYear()===now.getFullYear()?undefined:'numeric'});
    el.title = full;
    el.setAttribute('aria-label',full);
  }
}
formatEventTimes(document);
setInterval(()=>formatEventTimes(document),15000);
"""

APPROVAL_REFRESH = """
const bell = document.querySelector('.approval-bell');
const inbox = document.querySelector('#approval-inbox');
let refreshSequence = 0;
async function refreshInbox(opening = false) {
  if (document.hidden) return;
  const seq = ++refreshSequence;
  try {
    const response = await fetch('approval-bell', {cache:'no-store'});
    if (!response.ok) return;
    const fragment = new DOMParser().parseFromString(await response.text(), 'text/html');
    const button = fragment.querySelector('.approval-bell');
    const panel = fragment.querySelector('#approval-inbox');
    if (!button || !panel || seq !== refreshSequence) return;
    const queue = document.querySelector('.queue-link');
    const updatedQueue = fragment.querySelector('.queue-link');
    if (queue && updatedQueue && queue.innerHTML !== updatedQueue.innerHTML)
      queue.replaceChildren(...updatedQueue.childNodes);
    formatEventTimes(panel);
    bell.replaceChildren(...button.childNodes);
    bell.title = button.title;
    bell.setAttribute('aria-label', button.getAttribute('aria-label'));
    // Preserve in-progress owner policy edits if another account adds a request.
    if (inbox.matches(':popover-open') && inbox.querySelector('form[data-editing], details[open]')) return;
    if (inbox.innerHTML !== panel.innerHTML) inbox.replaceChildren(...panel.childNodes);
  } catch { /* Keep the last received inbox when the connection is unavailable. */ }
}
inbox.addEventListener('input', e => { if (e.target.form) e.target.form.dataset.editing = 'true'; });
inbox.addEventListener('toggle', e => {
  if (e.newState === 'open') refreshInbox(true);
  else inbox.querySelectorAll('form[data-editing]').forEach(form => delete form.dataset.editing);
});
document.addEventListener('visibilitychange', () => refreshInbox());
setInterval(() => refreshInbox(), 5000);
"""

QUEUE_REFRESH = """
const queueList = document.querySelector('.queue-list');
const messageRequests = new WeakMap();
async function loadMessages(panel, after='') {
  if (messageRequests.has(panel)) return;
  const controller = new AbortController();
  messageRequests.set(panel,controller);
  const timeout = setTimeout(()=>controller.abort(),20000);
  const body = panel.querySelector('.queue-messages-body');
  const status = panel.querySelector('[role=status]');
  const refresh = panel.querySelector('[data-queue-refresh]');
  const more = panel.querySelector('[data-queue-after]');
  const through = panel.dataset.through;
  status.textContent = status.dataset.loading;
  body.setAttribute('aria-busy','true');
  refresh.disabled = more.disabled = true;
  try {
    const query = new URLSearchParams({through,after:after || '0'});
    const response = await fetch('queue-messages?' + query,{cache:'no-store',signal:controller.signal});
    if (!response.ok) throw Error();
    const page = new DOMParser().parseFromString(await response.text(),'text/html').querySelector('.queue-message-page');
    if (!page || page.dataset.through !== through) throw Error();
    if (controller.signal.aborted) throw Error();
    if (!panel.matches(':popover-open')) return;
    for (const stamp of page.querySelectorAll('time.event-time')) {
      if (!Number.isFinite(Date.parse(stamp.dateTime))) stamp.remove();
    }
    formatEventTimes(page);
    const append = after && page.querySelector('.queue-message');
    if (after && !append) {
      // The remaining rows may have completed while the dialog was open.
      body.replaceChildren();
      more.hidden = true;
      messageRequests.delete(panel);
      return loadMessages(panel);
    }
    if (append) body.append(page);
    else body.replaceChildren(page);
    more.dataset.queueAfter = page.dataset.next;
    more.hidden = !page.dataset.next;
    status.textContent = '';
    if (append) {
      page.tabIndex = -1;
      page.focus({preventScroll:true});
      page.scrollIntoView({block:'start'});
    } else body.scrollTop = 0;
  } catch {
    if (messageRequests.get(panel) === controller) {
      body.replaceChildren();
      more.hidden = true;
      more.dataset.queueAfter = '';
      status.textContent = status.dataset.failed;
    }
  } finally {
    clearTimeout(timeout);
    if (messageRequests.get(panel) === controller) {
      messageRequests.delete(panel);
      body.removeAttribute('aria-busy');
      refresh.disabled = more.disabled = false;
    }
  }
}
queueList.addEventListener('toggle',event=>{
  const panel = event.target;
  if (!panel.matches('.queue-messages')) return;
  if (event.newState === 'open') loadMessages(panel);
  else {
    messageRequests.get(panel)?.abort();
    messageRequests.delete(panel);
    panel.querySelector('.queue-messages-body').replaceChildren();
    panel.querySelector('[role=status]').textContent = '';
    panel.querySelector('[data-queue-after]').hidden = true;
  }
},true);
queueList.addEventListener('click',event=>{
  const button = event.target.closest('[data-queue-refresh],[data-queue-after]');
  if (button) loadMessages(button.closest('.queue-messages'),button.dataset.queueAfter);
});
queueList.addEventListener('submit', async event=>{
  const form = event.target;
  if (!form.matches('.transfer-actions form')) return;
  event.preventDefault();
  if (form.hasAttribute('aria-busy')) return;
  form.setAttribute('aria-busy','true');
  const panel = form.closest('[popover]');
  form.querySelector('button:not([type=button])').disabled = true;
  try {
    const response = await fetch(form.action, {method:'POST', body:new URLSearchParams(new FormData(form)),
      redirect:'error', signal:AbortSignal.timeout(15000)});
    if (response.ok && (await response.json()).cancelled === true) {
      if (panel.matches(':popover-open')) panel.hidePopover();
      refreshQueue();
      return;
    }
  } catch { /* A lost receipt must never trigger a second cancellation. */ }
  form.removeAttribute('aria-busy');
  panel.querySelector('[role=alert]').hidden = false;
});
let refreshingQueue = false;
function reviewingQueue() {
  return queueList.querySelector(':popover-open, details[open]');
}
async function refreshQueue() {
  if (document.hidden || refreshingQueue || reviewingQueue()) return;
  refreshingQueue = true;
  try {
    const response = await fetch('queue-list',{cache:'no-store'});
    if (!response.ok) return;
    const next = new DOMParser().parseFromString(await response.text(),'text/html').querySelector('.queue-list');
    if (!next || reviewingQueue()) return;
    formatEventTimes(next);
    // A progress update alone must not replace focused queue actions.
    const currentTransfers = queueList.querySelector('.queue-transfers');
    const nextTransfers = next.querySelector('.queue-transfers');
    if (nextTransfers?.outerHTML !== currentTransfers?.outerHTML) {
      if (currentTransfers) currentTransfers.remove();
      if (nextTransfers) queueList.prepend(nextTransfers.cloneNode(true));
    }
    if (next.innerHTML !== queueList.innerHTML) queueList.replaceChildren(...next.childNodes);
  } catch { /* Keep the last successful snapshot until connectivity returns. */ }
  finally { refreshingQueue = false; }
}
document.addEventListener('visibilitychange',refreshQueue);
queueList.addEventListener('toggle',event=>{if(event.newState==='closed') refreshQueue();},true);
setInterval(refreshQueue,3000);
"""
