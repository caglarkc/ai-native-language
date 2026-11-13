"""Pure independent DEV oracle comparison. Does not execute Java.

A future isolated runner must provide independently generated nonces and records.
The result has no per-case details suitable for a model repair prompt.
"""
import base64
import binascii
import re
from baseline.oracles.controller import CASES

NONCE=re.compile(r'^[0-9a-f]{48}$')
MAX_OUTPUT=16384


def compare(task,nonces,records):
    if task not in CASES or not isinstance(nonces,dict) or set(nonces)!=set(CASES[task]): raise ValueError('invalid oracle scope')
    if any(not isinstance(x,str) or not NONCE.fullmatch(x) for x in nonces.values()) or len(set(nonces.values()))!=len(nonces): raise ValueError('invalid oracle nonces')
    if not isinstance(records,list) or len(records)>len(nonces): raise ValueError('invalid oracle records')
    seen=set();passed=True
    for record in records:
        if not isinstance(record,dict) or set(record)!={'case','exit','stdout'}: raise ValueError('invalid oracle record')
        case=record['case']
        if not isinstance(case,str) or case not in nonces or case in seen: raise ValueError('invalid or duplicate case')
        seen.add(case)
        status=record['exit'];raw=record['stdout']
        if (type(status) is not int and status!='timeout') or not isinstance(raw,bytes) or len(raw)>MAX_OUTPUT: raise ValueError('invalid oracle process output')
        prefix=(nonces[case]+':'+case+':').encode()
        lines=raw.splitlines()
        if status!=0 or len(lines)!=1 or not lines[0].startswith(prefix):
            passed=False;continue
        try: value=base64.b64decode(lines[0][len(prefix):],validate=True).decode('utf-8')
        except (ValueError,UnicodeError,binascii.Error): passed=False;continue
        if value!=CASES[task][case]: passed=False
    return {'passed':passed and seen==set(nonces)}
