"""Server-rendered ingress navigation, language preference and searchable Dot views."""
from contextlib import closing
from datetime import datetime, timezone
from accounts import MEMBER_REQUEST_TTL
from html import escape
from http.cookies import SimpleCookie, CookieError
from urllib.parse import parse_qs, urlencode
import sqlite3
import json

def event_time(value, tr):
    try:
        stamp = (datetime.fromtimestamp(value, timezone.utc) if isinstance(value,(float,int))
                 else datetime.fromisoformat(value.replace("Z","+00:00")))
        if stamp.tzinfo is None:
            raise ValueError()
        iso = stamp.astimezone(timezone.utc).isoformat(timespec='seconds')
    except (ValueError, AttributeError, OverflowError, OSError, TypeError):
        return f'<small class="event-time">{tr("Time unavailable")}</small>'
    return f'<time class="event-time" datetime="{iso}">{iso}</time>'


HE = {
    'Messages':'הודעות',
    'Time unavailable':'זמן לא ידוע',
    'Approvals and bookings':'אישורים ופעולות שמורות','Stale bookings':'פעולות שמורות שלא הסתיימו',
    'Clear booking':'סגירת פעולה','Confirm closure':'אישור סגירה','Uncertain':'מצב לא ידוע','Reserved':'שמורה',
    'Booking changed. Refresh before continuing.':'מצב הפעולה השתנה. יש לרענן לפני ההמשך.',
    'Close this booking permanently? Any delivery evidence is kept. The action cannot be retried.':'לסגור את הפעולה לצמיתות? פרטי המסירה יישמרו ולא יהיה ניתן לבצע את הפעולה שוב.',
    'Member replies are awaiting a dedicated responder connection.':'מענה למשתמשים מורשים ממתין לחיבור ייעודי של העוזר.',
    'Free-text member replies are awaiting policy review setup.':'מענה חופשי למשתמשים מורשים ממתין להגדרת בדיקת הכללים.',
    'Allowed rules/topics':'כללים ונושאים מותרים','Default Rules':'כללי ברירת מחדל','Edit':'עריכה','Add rule':'הוספת כלל','Rule':'כלל','Delete this rule?':'למחוק את הכלל?','View rules':'הצגת כללים',
    'Member rules':'כללים למשתמש','One rule per line':'כלל אחד בכל שורה','Edit rules':'עריכת כללים','Save rules':'שמירת כללים','Authorize a user':'אישור משתמש','Allowed topics':'נושאים מותרים','Member':'חבר בקבוצה','Search chats':'חיפוש צ׳אטים','Chat or roster unavailable.':'הצ׳אט או רשימת החברים אינם זמינים.','Set allowed topics':'הגדרת נושאים מותרים','Authorized Users':'משתמשים מורשים','Private chat':'צ׳אט פרטי','Group':'קבוצה',
    'Grant read access to all chats':'מתן הרשאת קריאה לכל הצ׳אטים',
    'Grant read and write access to all chats':'מתן הרשאת קריאה וכתיבה לכל הצ׳אטים',
    'Revoke all-chat access':'ביטול הרשאת הגישה לכל הצ׳אטים',
    'Individual chat approvals still apply.':'ההרשאות שניתנו בנפרד לצ׳אטים יישארו בתוקף.',
    'Confirm approval':'אישור ההרשאה',
    'Account-wide chat access':'גישה לכל הצ׳אטים בחשבון',
    'Applies to current and future chats. Cross-account use also requires delegation.':'חל על צ׳אטים קיימים ועתידיים. גישה מחשבון אחר דורשת גם הרשאה בין החשבונות.',
    'Individual chats':'הרשאות לפי צ׳אט','Read all chats':'קריאה בכל הצ׳אטים','Read and write all chats':'קריאה וכתיבה בכל הצ׳אטים',
    'Approve this chat':'אישור לצ׳אט הזה','Approve read for all chats':'אישור קריאה לכל הצ׳אטים',
    'Approve write for all chats':'אישור כתיבה לכל הצ׳אטים','Includes current and future chats in this account.':'כולל צ׳אטים קיימים ועתידיים בחשבון הזה.',
    'Read · All chats':'קריאה · כל הצ׳אטים', 'Write · Approved chats only':'כתיבה · צ׳אטים מאושרים בלבד',
    'Write · All chats':'כתיבה · כל הצ׳אטים', 'Read · Approved chats only':'קריאה · צ׳אטים מאושרים בלבד',
    "Access through":"גישה דרך", "Messages remaining":"הודעות שנותרו", "Manage in target account":"ניהול בחשבון היעד",
    'Revoke the saved webhook before replacing it.':'כדי להחליף את החיבור יש לבטל אותו תחילה.',
    'Accepted and active':'התקבל ופעיל','Webhook configured':'החיבור הוגדר','Webhook saved · inactive':'החיבור נשמר ואינו פעיל',
    'Revoke Grok webhook?':'לבטל את חיבור Grok?',
    'Home Assistant will remove the saved credentials and route future triggers to Dot.':'פרטי החיבור יימחקו מ־Home Assistant וההפעלות הבאות יועברו ל־Dot.',
    'What changes when I switch?':'מה משתנה בהחלפה?','Moves to the selected responder':'עוברות לעוזר הנבחר','Stays pinned':'נשארות בשיוך הקבוע',
    'Change assignment':'שינוי שיוך','Default responder':'עוזר ברירת המחדל','Automation':'אוטומציה','No assigned automations.':'אין אוטומציות משויכות.',
    'Automation assignments':'שיוך אוטומציות','Assignment':'שיוך','Follow default':'לפי ברירת המחדל','Follows Default':'לפי ברירת המחדל','Pinned':'שיוך קבוע','Backup unavailable':'הגיבוי אינו זמין','Pinned jobs keep their owner when the default changes.':'שיוך קבוע נשמר גם לאחר החלפת עוזר ברירת המחדל.',
    'Dashboard navigation':'ניווט בלוח הבקרה','WhatsApp responder':'העוזר שעונה בוואטסאפ','Select Dot or GrokBot.':'בחרו Dot או GrokBot.',
    'Paste the routine POST URL.':'הדביקו את כתובת ה־POST של השגרה.',
    'Paste the complete HTTPS POST URL from the routine panel.':'הדביקו את כתובת ה־HTTPS POST המלאה מלוח השגרה.',
    'Unsupported webhook host. Check the routine POST URL.':'שרת ה־Webhook אינו נתמך. בדקו את כתובת ה־POST של השגרה.',
    'Paste the webhook key or the complete Authorization: Bearer header.':'הדביקו את המפתח או את כותרת Authorization: Bearer המלאה.',
    'Enter the webhook URL and key before testing.':'הזינו כתובת ומפתח לפני הבדיקה.',
    'Enter the webhook URL and key before activation.':'הזינו כתובת ומפתח לפני ההפעלה.',
    "Save and test webhook only":"שמירה ובדיקת Webhook בלבד","Save responder":"שמירת הסוכן הפעיל","Webhook accepted":"בקשת הבדיקה התקבלה","Webhook acceptance unconfirmed":"קבלת הבדיקה לא אומתה","Check this ID in Grok routine history.":"בדקו את המזהה בהיסטוריית ההרצות של Grok.",
    "Pending chat approvals":"בקשות גישה לצ׳אטים הממתינות לאישור",
    'Active responder':'הסוכן הפעיל','Webhook':'Webhook','Not configured':'לא הוגדר',
    'Routine webhook URL':'כתובת ה־Webhook של השגרה','Webhook bearer key':'מפתח ה־Webhook',
    'Leave both fields empty to keep the saved webhook.':'השאירו את שני השדות ריקים כדי לשמור את החיבור הקיים.',
    'Resend trigger':'שליחת הפנייה מחדש','Notify the assigned responder again for the oldest waiting request in this chat?':'לשלוח למשיב שנבחר התראה נוספת על הבקשה הראשונה שממתינה בשיחה הזו?','This request changed. Refresh the queue.':'מצב הבקשה השתנה. יש לרענן את התור.',
    'Reset queue':'איפוס התור','Discard waiting requests and close outstanding invocations in this chat? This cannot be undone.':'למחוק בקשות בהמתנה ולסגור פניות פתוחות בשיחה הזו? לא ניתן לבטל פעולה זו.','Dispatch in progress. Refresh and try again.':'שליחה מתבצעת כעת. יש לרענן ולנסות שוב.','Queue needs reconciliation.':'נדרש בירור של מצב התור.',
    'Shared automation backups':'גיבויי אוטומציות משותפים','Queues':'תורים','Empty queue':'ריקון התור','Waiting':'בהמתנה','Started or awaiting reconciliation':'החלו או ממתינים לבירור','No active queues.':'אין תורים פעילים.','Settings':'הגדרות','GrokBot':'GrokBot',
    "Search chat permissions":"חיפוש הרשאות צ׳אט", "Revoke this permission?":"לבטל את ההרשאה הזו?",
    "Existing account policy":"מדיניות החשבון הקיימת",
    'Includes messages, reactions and other supported chat writes, including edits and deletions where allowed.':'כולל הודעות, תגובות ופעולות כתיבה נתמכות נוספות, לרבות עריכה ומחיקה כאשר הן מותרות.',
    'Grant Write permission':'הענקת הרשאת כתיבה',
    'Previous decisions':'החלטות קודמות','No requests are waiting for your approval.':'אין בקשות הממתינות לאישורך.',
    'No shared chat permissions have been approved here yet.':'עדיין לא אושרו כאן הרשאות צ׳אט משותפות.',
    'Chat permissions':'הרשאות צ׳אט','Shared connection · Dot and Codex':'חיבור משותף · Dot ו-Codex',
    'Read recent messages':'קריאת הודעות אחרונות','Send text messages':'שליחת הודעות טקסט',
    'Approve':'אישור','Decline':'דחייה','Revoke':'ביטול הרשאה','Review again':'בדיקה מחדש',
    'Pending':'ממתין','Approved':'אושר','Declined':'נדחה','Revoked':'בוטל',
    'No shared chat permission requests.':'אין בקשות הרשאה לצ׳אטים בחיבור המשותף.',
    'Access to other accounts':'גישה לחשבונות אחרים','Manage permissions':'ניהול הרשאות',
    'This account has no access to other WhatsApp accounts.':'לחשבון הזה אין גישה לחשבונות WhatsApp אחרים.',
    'Other Automations':'אוטומציות אחרות','Automation categories':'קטגוריות אוטומציה',
    'No backups in this category.':'אין גיבויים בקטגוריה הזו.',
    'Approve invocation access':'אישור הרשאת הפעלה',
    'Hosted responder connector':'חיבור העוזר המתארח',
    'Who can invoke Dot':'מי יכול להפעיל את Dot','Search people or groups':'חיפוש אנשים או קבוצות',
    'Revoke access':'ביטול הרשאה','Confirm revocation':'אישור ביטול ההרשאה',
    'No group invocation permissions.':'אין הרשאות להפעלת Dot בקבוצות.',
    'Add permissions':'הוספת הרשאות','Account permissions':'הרשאות חשבון','No access':'ללא גישה',
    'Read':'קריאה','Write':'כתיבה','Save':'שמירה','Close':'סגירה','No other accounts.':'אין חשבונות נוספים.',
    'Read allows lookup. Write also allows sending and deleting as the selected account.':'קריאה מאפשרת עיון. כתיבה מאפשרת גם לשלוח ולמחוק בשם החשבון שנבחר.',
    'Saved for future delegated access. Agent access is not active yet.':'ההגדרות נשמרות לשימוש עתידי. הגישה דרך הסוכן עדיין אינה פעילה.',

    'Deletion permanently removes the linked session, archived messages, reactions and temporary files from this app and frees its slot. This cannot be undone. Pairing again starts a new local archive.':'המחיקה מסירה לצמיתות את החיבור, ההודעות שבארכיון, התגובות והקבצים הזמניים מהיישום ומפנה מקום לחשבון אחר. אי אפשר לבטל את הפעולה. קישור מחדש ייצור ארכיון חדש.',
    'Chats on your phone, delivered files and existing backups remain. Review the device under Linked devices in WhatsApp.':'השיחות בטלפון, הקבצים שנמסרו והגיבויים הקיימים יישמרו. אפשר לבדוק את המכשיר ברשימת המכשירים המקושרים ב־WhatsApp.',
    'Accounts':'חשבונות','Dot connection':'חיבור Dot','Action history':'היסטוריית פעולות','Automation backups':'גיבויי אוטומציות',
    'Refresh list':'רענון הרשימה','Search':'חיפוש','Clear':'ניקוי','No matches.':'לא נמצאו תוצאות.','Language':'שפה',
    'Search accounts':'חיפוש חשבונות','Search automations':'חיפוש אוטומציות','Search actions':'חיפוש פעולות',
    'Search invocation names':'חיפוש שמות הפעלה','Search chat IDs or aliases':'חיפוש מזהי צ׳אט או כינויים',
    'Dashboard':'לוח בקרה','Running':'פעיל','Shared tunnel':'מנהרה משותפת','Account slots':'חשבונות בשימוש',
    'Tunnel client running':'לקוח המנהרה פעיל','Tunnel client restarting':'לקוח המנהרה מופעל מחדש','Disabled':'מושבת',
    'Shared plugin':'תוסף משותף','Configured':'מוגדר','Automation library':'ספריית אוטומציות',
    'These indicators describe the server configuration. A successful call from Dot verifies cloud access.':'המדדים מתארים את תצורת השרת. קריאה מוצלחת מ־Dot מאמתת גישה מהענן.',
    'Recent changes to automation action state, newest first.':'שינויים אחרונים במצב פעולות האוטומציות, מהחדש לישן.',
    'No recorded actions yet.':'עדיין לא נרשמו פעולות.','History unavailable.':'היסטוריה לא זמינה.',
    'reserved':'שוריינה','complete':'הושלמה','uncertain':'תוצאה לא ודאית',
    'WhatsApp accounts':'חשבונות WhatsApp','All accounts':'כל החשבונות','View account':'הצגת חשבון','Add account':'הוספת חשבון',
    'Display label':'שם לתצוגה','e.g. Personal':'למשל, אישי','No accounts added yet.':'עדיין לא נוספו חשבונות.',
    'Logged in':'מחובר','Signed out':'מנותק','Awaiting QR scan':'ממתין לסריקת QR','Worker starting':'השירות עולה',
    'Health check unavailable':'בדיקת תקינות אינה זמינה','Unknown session state':'מצב החיבור אינו ידוע',
    'This account is linked.':'החשבון מקושר.','On your phone, open WhatsApp → Linked devices → Link a device.':'בטלפון, פתחו את WhatsApp ← מכשירים מקושרים ← קישור מכשיר.',
    'WhatsApp has ended the pairing session.':'WhatsApp סיים את תהליך הקישור.','Waiting for WhatsApp. This page checks again automatically.':'ממתין ל־WhatsApp. העמוד יבדוק שוב אוטומטית.',
    'Invocation reactions':'תגובות הפעלה','Invocation emoji':'אימוג׳י להפעלה','Search reactions':'חיפוש תגובות',
    'Separate emoji with commas. Changes apply automatically.':'הפרידו בין האימוג׳ים בפסיקים. השינויים נכנסים לתוקף אוטומטית.',
    'Invocation settings':'הגדרות הפעלה','Invocation Names':'שמות הפעלה','Verified WhatsApp chat IDs':'מזהי צ׳אט מאומתים',
    'Invocation name':'שם הפעלה','WhatsApp chat ID':'מזהה צ׳אט','Delete':'מחיקה','Cancel':'ביטול','Add':'הוספה',
    'Confirm delete':'אישור מחיקה','Confirm deletion':'אישור מחיקה','No entries yet.':'עדיין אין רשומות.',
    'Changes take effect at the next app restart. Chat IDs here configure signal routing.':'השינויים יחולו בהפעלה הבאה של היישום. מזהי הצ׳אט כאן קובעים את ניתוב האותות.',
    'Danger zone':'אזור סכנה','Delete account':'מחיקת חשבון','Delete account?':'למחוק את החשבון?','Final confirmation':'אישור סופי',
    'Continue to final confirmation':'המשך לאישור סופי','Permanently delete account':'מחיקת החשבון לצמיתות',
    'Permanently remove this account and its local data from this app.':'מחיקת החשבון והנתונים המקומיים שלו מהיישום לצמיתות.',
    'Cancel and return to account':'ביטול וחזרה לחשבון','Cancel and return':'ביטול וחזרה',
    'Dot automation backups':'גיבויי האוטומציות של Dot','Library disabled.':'הספרייה מושבתת.','Backup library unavailable.':'ספריית הגיבויים אינה זמינה.',
    'Checkpoint saved':'נקודת המשך נשמרה','Awaiting checkpoint':'ממתין לנקודת המשך','Review deletion':'בדיקת מחיקה','Date unavailable':'תאריך לא זמין',
    'Definition':'הגדרה','Checkpoint':'נקודת המשך','Last change':'שינוי אחרון','saved in the MCP library':'שמורות בספריית MCP',
    'action(s) need reconciliation':'פעולות דורשות בירור','Delete backup':'מחיקת גיבוי','Permanently delete backup':'מחיקת הגיבוי לצמיתות',
    'Deleting this backup permanently removes its MCP definition, checkpoint and duplicate-send history. The native automation may still run. Stop its scheduler before deletion. Recovery requires an earlier HA backup.':'מחיקת הגיבוי תסיר לצמיתות את ההגדרה, נקודת ההמשך והיסטוריית מניעת הכפילויות. האוטומציה המקורית עשויה להמשיך לפעול. יש לעצור את התזמון לפני המחיקה. שחזור דורש גיבוי קודם של Home Assistant.',
}


def language(handler):
    query = parse_qs(handler.path.partition('?')[2])
    requested = query.get('lang', [''])[0]
    if requested in ('en', 'he'):
        return requested
    cookie = SimpleCookie()
    try:
        cookie.load(handler.headers.get('Cookie', ''))
    except CookieError:
        pass
    return 'he' if cookie.get('wa_dashboard_lang') and cookie['wa_dashboard_lang'].value == 'he' else 'en'


def controls(path, params, language):
    tr = lambda s: HE.get(s, s) if language == 'he' else s
    route = path.partition('?')[0].strip('/')
    if route != 'settings':
        prefix = '../' * route.count('/')
        return f'<nav class="dashboard-settings"><a class="open settings-entry" href="{prefix}settings"><svg class="settings-icon" aria-hidden="true" focusable="false" viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="M19.43 12.98a7.8 7.8 0 0 0 0-1.96l2.11-1.65-2-3.46-2.49 1a7.5 7.5 0 0 0-1.7-.98L15 3.27h-4l-.38 2.66a7.5 7.5 0 0 0-1.69.98l-2.49-1-2 3.46 2.11 1.65a7.8 7.8 0 0 0 0 1.96l-2.11 1.65 2 3.46 2.49-1a7.5 7.5 0 0 0 1.69.98l.38 2.66h4l.35-2.66a7.5 7.5 0 0 0 1.7-.98l2.49 1 2-3.46zM13 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z"/></svg> {tr("Settings")}</a></nav>'
    def links(entries):
        return ''.join(f'<a href="{escape(url, quote=True)}" aria-current="{str(active).lower()}">{text}</a>'
                       for url, text, active in entries)
    selector = links([('?' + urlencode(dict(params, lang=code)), label, code == language)
                      for code, label in [('en','English'), ('he','עברית')]])
    return f'<nav class="languages segments" aria-label="{tr("Language")}">{selector}</nav>'


def search(label, params, tr):
    q = params.get('q','')
    hidden = ''.join(f'<input type="hidden" name="{k}" value="{escape(params[k],quote=True)}">'
                     for k in ('tab','list','view') if k in params)
    return (f'<form role="search" class="filter" method="get">{hidden}<label>{tr(label)}'
            f'<input type="search" name="q" maxlength="160" dir="auto" value="{escape(q,quote=True)}"></label></form>')


def matches(query, *values):
    return any(query.casefold() in str(value or '').casefold() for value in values)


def history(server, params, tr):
    if not getattr(server,'library',None):
        return '<p>' + tr('Library disabled.') + '</p>'
    try:
        with closing(server.accounts.connect()) as db:
            rows = db.execute("""SELECT h.stamp,h.key,h.state,json_extract(d.definition,'$.name')
                FROM dashboard_action_history h JOIN dot_automations d USING(key) ORDER BY h.id DESC""").fetchall()
    except sqlite3.Error:
        return '<p>' + tr('History unavailable.') + '</p>'
    items = ''.join(f'<article class="account"><div><strong dir="auto">{escape(name)}</strong>'
                    f'<span class="ref">{escape(key)}</span></div><span class="state">{escape(tr(state))}</span>'
                    f'<time dir="ltr">{stamp}</time></article>' for stamp,key,state,name in rows
                    if matches(params.get('q',''),stamp,key,state,tr(state),name))
    return (f'<section class="panel"><h2>{tr("Action history")}</h2><p>{tr("Recent changes to automation action state, newest first.")}</p>'
            + search('Search actions',params,tr) + (items or '<p>'+tr('No matches.' if rows else 'No recorded actions yet.')+'</p>')+'</section>')

def invocation_people(server, params, tr):
    query = params.get('q','')
    rows = (authorized_rows(server,tr,root=True,query=query)
            + authorized_rows(server,tr,pending=False,root=True,query=query))
    empty = 'No matches.' if query else 'No group invocation permissions.'
    return search('Search people or groups',params,tr) + (''.join(rows) or f'<p>{tr(empty)}</p>')


def authorized_rows(server, tr, ref=None, pending=True, inbox=False, root=False, query=''):
    from member_picker import policy_fields
    with closing(server.accounts.connect()) as db:
        table = 'invocation_permission_requests' if pending else 'invocation_participants'
        action = 'r.action' if pending else "'grant'"
        rows = db.execute(f"""SELECT r.id,a.ref,a.name,r.group_name,r.participant_name,r.chat,{action},t.topics,t.revision,coalesce(m.rules,'[]'),coalesce(m.revision,0),{"r.expires-"+str(MEMBER_REQUEST_TTL) if pending else "NULL"}
            FROM {table} r JOIN accounts a ON a.request_key=r.generation
            LEFT JOIN invocation_topics t ON t.generation=r.generation AND t.chat=r.chat
            LEFT JOIN invocation_member_rules m ON m.grant_id={"r.prior" if pending else "r.id"}
            WHERE a.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?)
            {"AND r.expires>unixepoch()" if pending else ""}
            ORDER BY a.name,r.group_name,r.participant_name""", (ref,ref)).fetchall()
    cards = []
    for key,account,label,chat,person,jid,operation,topics,revision,encoded,rule_revision,created in rows:
        if not matches(query,label,chat,person):
            continue
        target = '' if root else '?inbox=1' if inbox else f'?account={account}&amp;view={"pending" if pending else "approved"}'
        prefix = '' if inbox or root else '../'
        choices = [('confirm-invoker','Approve' if operation=='grant' else 'Confirm revocation'),
                   ('decline-invoker','Decline')] if pending else [('revoke-invoker','Revoke access')]
        policy = escape(topics or '')
        hidden = (f'<input type="hidden" name="grant" value="{escape(key,quote=True)}">'
                  f'<input type="hidden" name="token" value="{escape(server.form_token,quote=True)}">')
        forms = []
        for route,title in choices:
            fields = ''
            if pending and operation=='grant' and route=='confirm-invoker':
                fields = (f'<input type="hidden" name="revision" value="{revision or 0}">'
                          + policy_fields(topics or '',tr))
            forms.append(f'<form method="post" action="{prefix}{route}{target}">{hidden}{fields}'
                         f'<button>{tr(title)}</button></form>')
        rules = json.loads(encoded)
        context = tr('Group')+' · '+escape(chat) if jid.endswith('@g.us') else tr('Private chat')
        if pending:
            cards.append(f'<article class="panel"><strong dir="auto">{escape(person)}</strong>{event_time(created,tr) if inbox else ""}<p>{context} · {escape(label)}</p>'+''.join(forms)+'</article>')
            continue
        from member_policy import cells, defaults, editor, hidden as field, popup, FLAT, SCOPE
        with closing(server.accounts.connect()) as db:
            generation,flat=db.execute('SELECT generation,id IN (SELECT grant_id FROM flat_member_grants) FROM invocation_participants WHERE id=?',(key,)).fetchone()
            _,base=defaults(db,generation)
        items=([topics] if topics and topics!=SCOPE and not flat else [])+rules
        view=popup('view-'+key,tr('View rules'),f'<h4>{tr("Default Rules")}</h4>'+cells(base)+f'<h4>{tr("Allowed rules/topics")}</h4>'+cells(items),tr)
        fields=hidden+field('topics',FLAT)+field('account',account)+field('revision',rule_revision)+field('topic_revision',revision or 0)
        edit=popup('edit-'+key,tr('Edit rules'),f'<form method="post" action="{prefix}member-rules">'+fields+editor(items,tr)+f'<button>{tr("Save rules")}</button></form>'+''.join(forms),tr)
        cards.append(f'<article class="member-row"><div><strong dir="auto">{escape(person)}</strong><small>{context} · {escape(label)}</small></div><div class="member-actions">{view}{edit}</div></article>')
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
          if (['chat-access-revoke','chat-access-revoke-policy','named-read-revoke','named-read-stop','revoke-invoker'].includes(action))
            sessionStorage.setItem(scrollKey, JSON.stringify({{list:listIdentity(),y:window.scrollY}}));
        }});

      }} catch {{ /* Storage may be disabled in embedded browsers. */ }}
    }})();
    </script>""" + f'<script nonce="{nonce}">' + LIVE_SEARCH + '</script>'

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
  form.addEventListener('submit', event => { event.preventDefault(); schedule(); });
})();
"""

def permission_heading(label, account, permission, action, key, token, tr):
    popup = escape(action + '-' + key, quote=True)
    return (f'<div class="listhead permission-heading"><h2 dir="auto">{escape(label)}</h2>'
            f'<button class="remove" type="button" popovertarget="{popup}">{tr("Revoke")}</button></div>'
            f'<div popover id="{popup}" role="dialog" aria-labelledby="{popup}-title">'
            f'<h2 id="{popup}-title">{tr("Revoke this permission?")}</h2>'
            f'<p><bdi>{escape(account)}</bdi> · <bdi>{escape(label)}</bdi> · <bdi>{escape(permission)}</bdi></p>'
            f'<form method="post" action="{escape(action)}"><input type="hidden" name="grant" value="{escape(key)}">'
            f'<input type="hidden" name="token" value="{escape(token)}"><div class="actions">'
            f'<button type="button" class="open" popovertarget="{popup}" popovertargetaction="hide">{tr("Cancel")}</button>'
            f'<button class="remove">{tr("Confirm revocation")}</button></div></form></div>')

RESPONDER_FORM = """
document.addEventListener('submit', async event => {
  const form = event.target;
  const panel = form.closest('#responder-settings');
  if (!panel) return;
  event.preventDefault();
  if (panel.hasAttribute('aria-busy')) return;
  panel.setAttribute('aria-busy','true');
  try {
    const body = new URLSearchParams(new FormData(form,event.submitter));
    const response = await fetch(form.action,{method:'POST',body,headers:{'X-Responder-Panel':'1'}});
    const doc = new DOMParser().parseFromString(await response.text(),'text/html');
    const next = doc.querySelector('#responder-settings');
    if (!next) throw new Error();
    next.open = true;
    panel.replaceWith(next);
    if (response.ok && document.querySelector('#assignments')) { location.assign('settings?responder=open#responder-settings'); return; }
    next.querySelector('summary').focus({preventScroll:true});
  } catch {
    location.reload();
  } finally {
    panel.removeAttribute('aria-busy');
  }
});
"""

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
    if (age >= 0 && age < 60000) el.textContent = lang === 'he' ? 'עכשיו' : 'Now';
    else if (day === now.toDateString()) el.textContent = clock;
    else if (day === yesterday.toDateString()) el.textContent = (lang === 'he' ? 'אתמול' : 'Yesterday') + ' · ' + clock;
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
    if (next.innerHTML !== queueList.innerHTML) queueList.replaceChildren(...next.childNodes);
  } catch { /* Keep the last successful snapshot until connectivity returns. */ }
  finally { refreshingQueue = false; }
}
document.addEventListener('visibilitychange',refreshQueue);
queueList.addEventListener('toggle',event=>{if(event.newState==='closed') refreshQueue();},true);
setInterval(refreshQueue,3000);
"""
