"""Guarded single NVIDIA request worker. No secret is written to artifacts.

The caller must supervise this process with the shared persistent budget. This
module alone is not an authorization or experiment runner.
"""
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import subprocess
import time
import urllib.error
import urllib.request
from baseline import remote_protocol, remote_capability
from baseline.operations import _unique
from baseline.feedback import VisibleFeedback, candidate_digest
from prototype.provider import NVIDIA_URL, NoRedirect

ROOT = Path(__file__).resolve().parents[1]
TASK_ROOT = ROOT / '.agent-local/f03-t04'


def _file(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > limit:
            raise ValueError('invalid request file')
        with os.fdopen(fd, 'rb', closefd=False) as stream: return stream.read(limit + 1)
    finally: os.close(fd)


def _key(fd):
    if not stat.S_ISFIFO(os.fstat(fd).st_mode): raise ValueError('key pipe required')
    data = bytearray()
    while len(data) <= 4096:
        chunk = os.read(fd, 4097 - len(data))
        if not chunk: break
        data.extend(chunk)
    if len(data) < 16 or len(data) > 4096 or any(x < 33 or x > 126 for x in data):
        raise ValueError('invalid key')
    return data.decode('ascii')


def _clean_head():
    head=subprocess.run(['/usr/bin/git','rev-parse','HEAD'],cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,text=True,check=True,timeout=10).stdout.strip()
    dirty=subprocess.run(['/usr/bin/git','status','--porcelain=v1','--untracked-files=all'],cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,text=True,check=True,timeout=10).stdout
    if dirty: raise RuntimeError('repository changed after evidence capture')
    return head


def exchange(task, arm, source, request_path, output_path, key_fd, permit_fd, *, opener=None):
    from baseline.remote_gpu_policy import require_supported
    require_supported()
    from baseline.guard_context import worker
    request=Path(request_path); output=Path(output_path); root=TASK_ROOT.resolve()
    for path in (request,output):
        if not path.is_absolute() or path.is_symlink() or not path.parent.resolve().is_relative_to(root):
            raise ValueError('worker paths outside task storage')
    raw=_file(request,remote_protocol.MAX_REQUEST_BYTES)
    digest=hashlib.sha256(raw).hexdigest()
    with worker(permit_fd,role='remote_model',task=task,arm=arm,request_sha256=digest):
        return _exchange(task,arm,source,request_path,output_path,key_fd,expected_sha256=digest,opener=opener)


def _exchange(task, arm, source, request_path, output_path, key_fd, *, expected_sha256, opener=None):
    """Perform exactly one request; transport uncertainty never implies no cost."""
    from baseline.remote_gpu_policy import require_supported
    require_supported()
    from baseline.sandbox.guard import require_ready
    from baseline.review_guard import require_reviewed
    require_ready(); require_reviewed()
    request_path, output_path = Path(request_path), Path(output_path)
    root = TASK_ROOT.resolve()
    for path in (request_path, output_path):
        if not path.is_absolute() or path.is_symlink() or not path.parent.resolve().is_relative_to(root):
            raise ValueError('worker paths outside task storage')
    if output_path.exists(): raise ValueError('output exists')
    raw = _file(request_path, remote_protocol.MAX_REQUEST_BYTES)
    if hashlib.sha256(raw).hexdigest()!=expected_sha256: raise ValueError('request changed after authorization')
    try:
        payload = json.loads(raw, object_pairs_hook=_unique)
        visible = json.loads(payload['messages'][1]['content'], object_pairs_hook=_unique)
        messages=payload['messages']
        feedback=None
        if len(messages)==3:
            text=json.loads(messages[2]['content'],object_pairs_hook=_unique)
            if set(text)!={'source','status','detail'} or text['source']!='visible_test': raise ValueError('invalid feedback')
            feedback=VisibleFeedback(task,arm,candidate_digest(task,source),text['status'],text['detail'])
        elif len(messages)!=2: raise ValueError('invalid messages')
        expected = remote_protocol.request(task, source, visible['typed_locators'], arm, feedback)
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        raise ValueError('invalid request') from None
    if raw != expected: raise ValueError('request does not match registered DEV context')
    key = _key(key_fd)
    os.close(key_fd)
    result = {'status': 'provider_transport', 'request_sha256': hashlib.sha256(raw).hexdigest(),
              'response': None, 'http_status': None, 'roundtrip_seconds': None,
              'remote_gpu_seconds': None, 'provider_work_may_continue': True, 'worker_pid': os.getpid()}
    start = time.monotonic()
    try:
        req = urllib.request.Request(NVIDIA_URL, data=raw, headers={'Authorization': 'Bearer '+key,
                  'Content-Type': 'application/json', 'Accept': 'application/json'}, method='POST')
        try:
            with (opener or urllib.request.build_opener(NoRedirect)).open(req, timeout=180) as res:
                status=res.status
                if type(status) is not int or not 100<=status<=599:
                    raise ValueError('invalid HTTP status')
                result['http_status']=status
                if status!=200:
                    # 202 may still be executing; other unexpected statuses are
                    # equally inconclusive. Never persist their bodies/request IDs.
                    result['status']='provider_pending' if status==202 else 'provider_http'
                else:
                    response=res.read(remote_protocol.MAX_RESPONSE_BYTES + 1)
                    if key.encode() in response:
                        result['status']='secret_in_response'
                    else:
                        result['response']=remote_protocol.response(response)
                        result['status']=result['response']['status']
                        if key in json.dumps(result['response'],ensure_ascii=False):
                            result['response']=None
                            result['status']='secret_in_response'
                        # A malformed, oversized or unfinished response cannot
                        # prove provider-side termination. Keep budget blocked.
                        if result['status'] in ('complete','model_truncated'):
                            result['provider_work_may_continue']=False
        except urllib.error.HTTPError as exc:
            result['status'] = 'provider_http'; result['http_status'] = exc.code
            exc.close()
        except (OSError, TimeoutError, ValueError):
            pass
    finally:
        result['roundtrip_seconds'] = time.monotonic() - start
    data = (json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(',', ':'))+'\n').encode()
    if key.encode() in data: raise RuntimeError('secret found in output')
    del key
    fd = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as out:
        out.write(data); out.flush(); os.fsync(out.fileno())
    return result


def main():
    if len(sys.argv) != 8: raise ValueError('task arm source request output key-fd permit-fd required')
    exchange(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], int(sys.argv[6]), int(sys.argv[7]))

if __name__ == '__main__': main()
