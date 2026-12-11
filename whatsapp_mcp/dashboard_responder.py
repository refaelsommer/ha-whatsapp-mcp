"""Apply responder settings reviewed through HA ingress."""
import responder
import responder_settings_views


def update(handler, form, theme):
    revoking = handler.path == '/responder-revoke'
    fields = {'token', 'reviewed', 'confirm'} if revoking else {'token', 'reviewed', 'mode', 'url', 'secret'}
    if (form.keys() - fields or any(len(values) != 1 for values in form.values())
            or not handler.valid_form_token(form.get('token', [''])[0])):
        return handler.reply(403, 'Invalid settings form')
    if revoking and form.get('confirm') != ['yes']:
        return handler.reply(403, 'Confirmation required')
    partial = handler.headers.get('X-Responder-Panel') == '1'
    mode = form.get('mode', [''])[0]
    try:
        # Older forms have no saved selection to compare. An empty stamp
        # requires the administrator to review the fresh settings.
        reviewed = form.get('reviewed', [''])[0]
        if revoking:
            responder.revoke(handler.server.accounts, expected=reviewed)
        else:
            responder.save(handler.server.accounts, mode, form.get('url', [''])[0],
                           form.get('secret', [''])[0], expected=reviewed)
    except responder.FormError as error:
        stale = isinstance(error, responder.SettingsChanged)
        code = 409 if stale else 400
        editor = responder_settings_views.panels(handler.server, handler.tr, error=error,
            selected=None if stale else mode, responder_only=not stale)
        if partial:
            return handler.reply(code, editor)
        title = handler.tr('Settings')
        return handler.reply(code, f'<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>{theme}<main><a class="back-button" href="settings">{title}</a>{editor}</main></html>')
    if partial:
        return handler.reply(200, responder_settings_views.panels(handler.server, handler.tr, responder_only=True))
    return handler.redirect('settings?responder=open#responder-settings')
