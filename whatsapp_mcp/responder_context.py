"""Task-local identity and verified source flags for hosted responder calls."""
from contextlib import contextmanager
from contextvars import ContextVar

caller = ContextVar('whatsapp_responder', default='dot')
include_verified_source = ContextVar('include_verified_source', default=False)


@contextmanager
def grok_request(*, source=False):
    identity = caller.set('grok')
    context = include_verified_source.set(source)
    try:
        yield
    finally:
        include_verified_source.reset(context)
        caller.reset(identity)


# Only a server-generated ID and a trace callback cross synchronous tool boundaries.
request_trace = ContextVar('whatsapp_request_trace', default=None)


def trace_stage(stage, **fields):
    active = request_trace.get()
    if active:
        active[1](stage, **fields)
