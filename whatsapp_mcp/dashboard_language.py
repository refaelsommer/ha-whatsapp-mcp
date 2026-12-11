"""English/Hebrew dashboard preferences and translations."""
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

COOKIE_NAME = 'wa_dashboard_lang'
COOKIE_LIFETIME_SECONDS = 365 * 24 * 60 * 60

HE = {
    'Add name':'הוספת שם','Add emoji':'הוספת אימוג׳י','Add chat ID':'הוספת מזהה צ׳אט',
    'Enter one invocation name.':'יש להזין שם הפעלה אחד.',
    'Enter the verified WhatsApp chat ID.':'יש להזין את מזהה הצ׳אט המאומת בוואטסאפ.',
    'Separate emoji with commas. 👀, 🤔, ✅ and ❌ are reserved for progress.':'ניתן להפריד בין כמה אימוג׳ים בפסיקים. האימוג׳ים 👀, 🤔, ✅ ו־❌ שמורים להצגת התקדמות.',
    'Changes apply automatically.':'השינויים נכנסים לתוקף אוטומטית.',
    'Changes take effect at the next app restart.':'השינויים ייכנסו לתוקף בהפעלה הבאה של היישום.',
    'Responder settings or assignments changed. Review the current selection before saving.':'הגדרות העוזר או שיוכי המשימות השתנו. יש לבדוק את הבחירה העדכנית לפני השמירה.',
    'This invocation is unavailable for recovery. Check its current status.':'לא ניתן לבצע שחזור לפנייה הזו. יש לבדוק את מצבה הנוכחי.',
    'The recovery journal is unavailable. Check the invocation status.':'יומן השחזור אינו זמין. יש לבדוק את מצב הפנייה.',
    'The dashboard database is unavailable. Check the current state before retrying.':'מסד הנתונים של לוח הבקרה אינו זמין. יש לבדוק את המצב הנוכחי לפני ניסיון נוסף.',
    'Account or role changed. Reload the dashboard.':'החשבון או הרשאת הגישה השתנו. יש לרענן את לוח הבקרה.',
    'This account was removed or is being removed. Open Add account for a new request.':'החשבון נמחק או נמצא בתהליך מחיקה. יש לפתוח את ״הוספת חשבון״ לבקשה חדשה.',
    'Connection details':'פרטי חיבור',
    'Messages':'הודעות',
    'Time unavailable':'זמן לא ידוע',
    'Approvals and bookings':'אישורים ופעולות שמורות','Stale bookings':'פעולות שמורות שלא הסתיימו',
    'Clear booking':'סגירת פעולה','Confirm closure':'אישור סגירה','Uncertain':'מצב לא ידוע','Reserved':'שמורה',
    'Booking changed. Refresh before continuing.':'מצב הפעולה השתנה. יש לרענן לפני ההמשך.',
    'Close this booking permanently? Any delivery evidence is kept. The action cannot be retried.':'לסגור את הפעולה לצמיתות? פרטי המסירה יישמרו ולא יהיה ניתן לבצע את הפעולה שוב.',
    'Member replies are awaiting a dedicated responder connection.':'מענה למשתמשים מורשים ממתין לחיבור ייעודי של העוזר.',
    'Free-text member replies are awaiting policy review setup.':'מענה חופשי למשתמשים מורשים ממתין להגדרת בדיקת הכללים.',
    'Allowed rules/topics':'כללים ונושאים מותרים','Default Rules':'כללי ברירת מחדל','Edit':'עריכה','Add rule':'הוספת כלל','Rule':'כלל','Delete this rule?':'למחוק את הכלל?','View rules':'הצגת כללים',
    'Reload and check the current rules before saving.':'יש לרענן ולבדוק את הכללים העדכניים לפני השמירה.',
    'Check the current member, request and rules before approving.':'יש לבדוק את המשתמש, את הבקשה ואת הכללים העדכניים לפני האישור.',
    'This permission request is no longer pending.':'בקשת ההרשאה כבר אינה ממתינה לאישור.',
    'This member grant is no longer active.':'ההרשאה של המשתמש כבר אינה פעילה.',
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
    return 'he' if cookie.get(COOKIE_NAME) and cookie[COOKIE_NAME].value == 'he' else 'en'


def preference_cookie(headers, language):
    prefix = headers.get('X-Forwarded-Prefix') or headers.get('X-Ingress-Path', '')
    base = prefix.rstrip('/')
    if not base.startswith('/') or not base.isascii() or not all(c.isalnum() or c in '/_-' for c in base):
        base = ''
    return f'{COOKIE_NAME}={language}; Path={base}/; Max-Age={COOKIE_LIFETIME_SECONDS}; HttpOnly; SameSite=Lax'
