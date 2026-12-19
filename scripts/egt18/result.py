"""Fail-closed result parser; never return raw guest output."""
import re


def parse_result(data, nonce):
    if not isinstance(data, bytes) or len(data) > 128 * 1024 or not data.endswith(b'\n') or not re.fullmatch(r'[0-9a-f]{32}', nonce):
        raise ValueError('invalid output or nonce')
    lines = data.splitlines()
    results = [line for line in lines if line.startswith(b'EGT18_RESULT:')]
    expected = b'EGT18_RESULT:' + nonce.encode() + b':'
    if len(results) != 1 or not results[0].startswith(expected):
        raise ValueError('missing, duplicate or mismatched result')
    status = results[0][len(expected):]
    allowed = {b'PASS:PASS', b'PASS:FAIL', b'PASS:NOT_RUN', b'FAIL:NOT_RUN'}
    if status not in allowed:
        raise ValueError('invalid status')
    return tuple(status.decode('ascii').split(':'))
