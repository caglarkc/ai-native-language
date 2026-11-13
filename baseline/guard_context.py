"""Process-local execution context rooted in live review or a scoped pipe.

The coordinator, signing authority, same UID and GitHub evidence are trusted.
No caller-provided snapshot, environment switch or JSON opens a guard.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from baseline import remote_capability

_context=ContextVar('f03_execution_context',default=None)


def authorized():
    return _context.get() in ('coordinator','local_coordinator','local_model','remote_model','visible_test','oracle')


def remote_model_authorized():
    return _context.get() in ('coordinator','remote_model')


@contextmanager
def coordinator(comment_id, *, stage='remote'):
    from baseline.enablement_snapshot import capture
    if stage not in ('remote','runtime'):raise ValueError('invalid execution evidence stage')
    # Fail before opening any descriptor or executing generated code.
    remote_capability._key()
    if not (remote_capability.ROOT/'used.sqlite').is_file(): raise RuntimeError('replay authority missing')
    observed=capture(comment_id,stage=stage)
    if observed.get('stage')!=stage:raise RuntimeError('execution evidence unavailable')
    token=_context.set('coordinator' if stage=='remote' else 'local_coordinator')
    try:yield
    finally:_context.reset(token)


@contextmanager
def worker(fd,*,role,task,arm,request_sha256,stage='remote'):
    import os
    from baseline.remote_worker import _clean_head
    try:
        remote_capability.consume(fd,head=_clean_head(),role=role,task=task,arm=arm,request_sha256=request_sha256,stage=stage)
    finally:os.close(fd)
    token=_context.set(role)
    try:yield
    finally:_context.reset(token)
