"""Authenticated tool outcomes. Never echo request values or raw provider errors."""
import json
import sqlite3

from automation_schema import DefinitionError


# These messages contain no request values and identify pre-dispatch corrections.
FINISH_VALIDATION_ERRORS = frozenset({
    'Use checkpoint_revision returned by invocation_start',
    'Expected AI-identified final response',
    'Choose one final response or cancellation',
    'Queued finish requires a text reply and configured worker',
    'Extended reply requires a synchronous Dot note',
    'Missing whole note recognition receipt', 'Missing voice window',
})

FINISH_STOPS = frozenset({
    'Invocation closed. Stop without retry.', 'Invocation delivery unavailable',
    'Stale finish reservation or checkpoint', 'Invocation cannot be cancelled without reconciliation',
    'Finish job already exists', 'Completed action is immutable', 'Active requesting account required',
    'Invocation delivery already recorded', 'Invalid acknowledgment receipt',
    'This route requires an AI-identified quoted reply',
})

START_ERRORS = frozenset({
    'Invocation cleared from queue',
    'Previous responder execution outstanding', 'Invocation already journaled',
    'Unavailable invocation account', 'Unavailable automation', 'Choose one invocation source',
    'Exact invocation source required', 'Existing executor token required',
    'Use a unique invocation executor', 'Invalid executor', 'Invocation operation unavailable',
    'Owner request unavailable in this group', 'Account unavailable', 'Invalid invocation source',
    'Earlier invocation queued', 'Lease unavailable', 'Reconcile outstanding action first',
})


LOOKUPS = {'automation_get', 'automation_revision', 'checkpoint_get'}
# Only fixed diagnostics. Schema validation separately constructs paths from trusted fields.
SAFE_REASONS = START_ERRORS | {
    'Fresh invocation unavailable', 'Fresh invocation source unavailable', 'Invocation archive unavailable',
    'Unverified invocation', 'Invocation send scope unverified', 'Expired or stale executor',
    'Invocation outside approved route', 'Shared Write permission required', 'Earlier invocation queued',
    'Lease unavailable', 'Reconcile outstanding action first', 'Checkpoint changed', 'Invocation lease active',
    'Invocation unavailable or requires reconciliation', 'Scheduled post binding unavailable',
    'Scheduled post route unavailable', 'Scheduled post binding changed', 'Scheduled occurrence expired',
    'Scheduled source unverified', 'Scheduled source date mismatch', 'Scheduled change already bound',
    'Active invocation required', 'Invalid action key', 'Invalid automation arguments',
    'Invocation action managed by finish', 'Invalid account binding', 'Route outside declared accounts',
    'Invalid automation definition', 'Invalid automation key', 'Record too large',
    'Use a private HA credential binding', 'Account binding is immutable; use a new key',
    'Revision conflict or library full', 'Invalid revision', 'Conflicting account selector',
    'Invalid compact option', 'Invalid reaction', 'An exact outgoing message ID is required',
    'Account permission changed', 'Invalid attachment request', 'Invalid profile picture request',
}


def outcome(value, failed):
    return dict(isError=failed, structuredContent=value, content=[dict(type='text', text=json.dumps(value))])


def invocation_cancelled(*, job_id=None):
    """Only for a verified user stop before any final dispatch."""
    job = dict(job_id=job_id,receipt=None) if job_id else {}
    return outcome(dict(**job, state='cancelled', reason_code='cancelled_by_user', stop=True,
                        automatic_retry=False, reason='The user deliberately cancelled this request by removing the reaction.',
                        next_step='Stop silently now, including parent and recovery agents. Do not retry, resend, react, '
                                  'send separately, start a new request or use another tool to answer.'), False)


def failure(code, reason, *, next_step=None, **fields):
    advice = {
        'INVALID_ARGUMENT': 'Check the named fields against the current tool schema.',
        'FINISH_INPUT_INVALID': 'Check the original invocation and its checkpoint. Do not start another invocation.',
        'AUTOMATION_STANDBY': 'Stop and preserve the existing checkpoint.',
    }
    return outcome(dict(error_code=code, reason=reason, next_step=next_step or advice.get(code,
                        'Stop and preserve state. Reconcile any uncertain write before retrying.'), **fields), True)


def classify(operation, exc):
    if isinstance(exc, DefinitionError):
        return failure('INVALID_ARGUMENT', str(exc))
    if isinstance(exc, ValueError):
        reason = str(exc)
        if operation in LOOKUPS and reason == 'Unavailable automation':
            return outcome(dict(state='not_found', found=False,
                                reason='No matching automation in the current library view.'), False)
        if operation.endswith('__invocation_start') and reason == 'Fresh invocation unavailable':
            return failure('INVOCATION_SOURCE_UNVERIFIED',
                           'No matching fresh invocation could be verified. This does not establish a chat permission denial.',
                           automatic_retry=False, next_step='Stop. Never retry, finish or send separately. Only process a fresh authenticated wake.')
        if operation.endswith('__invocation_start') and reason == 'Invocation closed. Stop without retry.':
            return failure('REQUEST_DENIED', reason, automatic_retry=False,
                           next_step='Stop silently. Never restart or send separately, including from a parent agent.')
        if operation.endswith('__invocation_finish') and reason in FINISH_VALIDATION_ERRORS:
            return failure('FINISH_INPUT_INVALID', reason)
        if operation.endswith('__invocation_finish') and reason in FINISH_STOPS:
            return failure('FINISH_RECONCILIATION_REQUIRED', reason, automatic_retry=False,
                           next_step='Stop. Reconcile the exact action and receipt. Never repeat the reply or claim a new lease.')
        if reason == 'Expired or stale executor' and (operation.endswith('__invocation_finish') or operation == 'automation_lease'):
            return failure('REQUEST_DENIED', reason, automatic_retry=False,
                           next_step='Stop all work on this lease. Do not finish, send separately or restart. Reconcile the original action.')
        if operation.endswith('__invocation_steer'):
            return failure('STEER_UNAVAILABLE', 'The original owner lease, queued instruction or acknowledgment could not be verified.',
                           automatic_retry=False, next_step='Stop. Reconcile only the original request. Never repeat a status answer or send separately.')
        if reason in SAFE_REASONS:
            return failure('REQUEST_DENIED', reason)
        if operation.endswith('__invocation_finish'):
            return failure('SCOPE_OR_INPUT_REJECTED',
                           'Finish rejected. Verify the exact account, chat, source message, executor, epoch and lane checkpoint from the original start.',
                           automatic_retry=False, next_step='Reconcile the original dispatch before any further action. Do not send a second reply.')
        if operation.endswith('__list_messages'):
            return failure('SCOPE_OR_INPUT_REJECTED',
                           'Message read rejected. Check the exact chat, current read scope and list_messages fields.')
        return failure('SCOPE_OR_INPUT_REJECTED',
                       'Check the tool name, arguments and existing account scope. Reconcile any write before retrying.')
    if isinstance(exc, (OSError, RuntimeError, sqlite3.Error)):
        return failure('ACCOUNT_SERVICE_UNAVAILABLE',
                       'Account service unavailable. Check status before retrying a write.')
    return failure('INTERNAL_TOOL_ERROR',
                   'The service could not complete the tool request. Preserve state and verify any write before retrying.')
