"""Reduce verified, isolated visible-check records to bounded model feedback.

No Java is executed here; unknown/interrupted process results do not enable repair.
"""
import re

HASH=re.compile(r'^[0-9a-f]{64}$')
FIELDS={'phase','task','arm','candidate_sha256','status','exit_code','stderr'}


def summarize(task,arm,candidate_sha256,compile_record,test_record=None):
    if not isinstance(task,str) or not task or arm not in ('A','B') or not isinstance(candidate_sha256,str) or not HASH.fullmatch(candidate_sha256): raise ValueError('invalid visible scope')
    def check(rec,phase):
        if not isinstance(rec,dict) or set(rec)!=FIELDS or (rec['phase'],rec['task'],rec['arm'],rec['candidate_sha256'])!=(phase,task,arm,candidate_sha256): raise ValueError('visible record identity mismatch')
        if not isinstance(rec['stderr'],bytes) or len(rec['stderr'])>16384: raise ValueError('invalid visible stderr')
        status,code=rec['status'],rec['exit_code']
        if status=='completed' and type(code) is int and code==0: return 'pass'
        if status=='failed' and type(code) is int and code!=0: return 'failure'
        if status=='timeout' and (code is None or type(code) is int): return 'timeout'
        raise ValueError('visible result incomplete or inconsistent')
    def detail(rec):
        # At most 4096 bytes of independently captured visible stderr, UTF-8 replacement-safe.
        data=rec['stderr'][-4000:].decode('utf-8','replace')
        while len(data.encode('utf-8'))>4096: data=data[1:]
        return data
    compile_state=check(compile_record,'compile')
    if compile_state!='pass':
        if test_record is not None: raise ValueError('test cannot run after failed compile')
        return {'status':'timeout' if compile_state=='timeout' else 'compile_failure','detail':detail(compile_record)}
    if test_record is None: raise ValueError('visible test result missing')
    test_state=check(test_record,'test')
    if test_state=='pass': return {'status':'pass','detail':''}
    return {'status':'timeout' if test_state=='timeout' else 'test_failure','detail':detail(test_record)}
