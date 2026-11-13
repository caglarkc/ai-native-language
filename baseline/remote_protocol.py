"""Offline NVIDIA request/response protocol for F03 DEV comparisons.

No credentials, network, execution, or authorization are handled here. The
existing execution guards remain mandatory. Usage is provider-reported only.
"""
import hashlib
import json
from pathlib import Path
from baseline.context import context
from baseline.inputs import FILES, model_input
from baseline.feedback import VisibleFeedback, candidate_digest
from baseline.operations import _unique
from prototype.provider import NVIDIA_MODEL

MAX_REQUEST_BYTES = 262144
MAX_RESPONSE_BYTES = 4194304


def request(task, source, locators, arm, feedback=None):
    if task not in FILES: raise ValueError('unknown DEV task')
    source = Path(source)
    expected = Path(__file__).resolve().parent / 'dev' / task
    if source.is_symlink(): raise ValueError('unsafe source')
    if feedback is None:
        if source.resolve() != expected.resolve(): raise ValueError('initial request requires registered DEV source')
    else:
        task_root = Path(__file__).resolve().parents[1] / '.agent-local/f03-t04'
        if not isinstance(feedback, VisibleFeedback) or not source.resolve().is_relative_to(task_root.resolve()):
            raise ValueError('repair requires task-owned candidate and visible feedback')
        if candidate_digest(task,source) != feedback.candidate_sha256: raise ValueError('repair candidate mismatch')
        original=model_input(task,expected); candidate=model_input(task,source)
        if any(original[n]!=candidate[n] for n in ('VisibleTest.java','PROMPT.md')):
            raise ValueError('protected DEV context changed')
    messages = context(task, source, locators, arm)
    if feedback is not None:
        messages.append({'role':'user','content':feedback.render(task,arm)})
        if candidate_digest(task,source) != feedback.candidate_sha256: raise RuntimeError('candidate changed')
    payload = {'model': NVIDIA_MODEL, 'messages': messages, 'stream': False,
               'max_tokens': 2048, 'reasoning_effort': 'none'}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    if len(raw) > MAX_REQUEST_BYTES:
        raise ValueError('request exceeds byte limit')
    return raw


def _tokens(usage):
    if not isinstance(usage, dict): usage = {}
    details = usage.get('completion_tokens_details')
    if not isinstance(details, dict): details = {}
    def count(value):
        return value if type(value) is int and value >= 0 else None
    return {'prompt_tokens': count(usage.get('prompt_tokens')),
            'completion_tokens': count(usage.get('completion_tokens')),
            'total_tokens': count(usage.get('total_tokens')),
            'reasoning_tokens': count(details.get('reasoning_tokens'))}


def response(raw):
    """Classify untrusted response without altering or repairing model content."""
    result = {'status': 'invalid_envelope', 'finish_reason': None,
              'usage': _tokens(None), 'content': None, 'response_sha256': None}
    if not isinstance(raw, bytes) or len(raw) > MAX_RESPONSE_BYTES:
        result['status'] = 'response_too_large' if isinstance(raw, bytes) else 'invalid_envelope'
        return result
    result['response_sha256'] = hashlib.sha256(raw).hexdigest()
    try:
        envelope = json.loads(raw, object_pairs_hook=_unique,
                              parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        if not isinstance(envelope, dict): return result
        result['usage'] = _tokens(envelope.get('usage'))
        choices = envelope['choices']
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict): return result
        choice = choices[0]
        reason = choice['finish_reason']
        if not isinstance(reason, str): return result
        result['finish_reason'] = reason
        if reason == 'length':
            result['status'] = 'model_truncated'
        elif reason != 'stop':
            result['status'] = 'model_unfinished'
        else:
            content = choice['message']['content']
            if not isinstance(content, str): return result
            result['status'] = 'complete'
            result['content'] = content
        return result
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, RecursionError):
        return result


def aggregate(attempts):
    """Unknown counts remain unknown; failures and repairs stay in denominator."""
    if not isinstance(attempts, list): raise ValueError('attempt list required')
    fields = ('prompt_tokens', 'completion_tokens', 'total_tokens', 'reasoning_tokens')
    totals = {}
    for field in fields:
        values = [a['usage'].get(field) if isinstance(a,dict) and isinstance(a.get('usage'),dict) else None for a in attempts]
        totals[field] = sum(values) if all(type(v) is int and v >= 0 for v in values) else None
    return {'calls': len(attempts), 'usage': totals,
            'statuses': [a.get('status') for a in attempts], 'remote_gpu_seconds': None}
