"""Pinned, budgeted 9B artifact download under the user's local choice.

No request is made at import. The caller must use the trusted same-UID
coordinator and explicit local-choice decision. No credentials, external caches,
automatic retry or model inference are used.
"""
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
import urllib.parse
import urllib.request
from baseline import model_integrity as integrity
from baseline.integrity_worker import TASK_ROOT,MODEL_ROOT

IDENTITY=integrity.REPO_ROOT/'docs/experiments/F03-T04-model-identity.json'
LOCAL_CHOICE_SHA256='64a61330990e97acbec74185e65c1f79f62dd7cb2b0773f0d8da4416df9be1cb'
CHUNK=4*1024**2
CHECK_INTERVAL=16*1024**2
SCRATCH_RESERVE=128*1024**2
ALLOWED_HOSTS=frozenset({'huggingface.co','us.aws.cdn.hf.co'})


class ScopedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        parsed=urllib.parse.urlsplit(newurl)
        if parsed.scheme!='https' or parsed.hostname not in ALLOWED_HOSTS or parsed.username or parsed.password:
            raise ValueError('unapproved download redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def _download_file(opener,url,path,meta,deadline,headroom):
    """Write one new file, checking length, pinned content and bounded headroom."""
    if time.monotonic()>=deadline:raise TimeoutError('download deadline')
    req=urllib.request.Request(url,headers={'Accept-Encoding':'identity','User-Agent':'F03-local-artifact/1'})
    timeout=min(30,max(.001,deadline-time.monotonic()))
    with opener.open(req,timeout=timeout) as response:
        if response.status!=200:raise ValueError('artifact response status')
        try:length=int(response.headers.get('Content-Length',''))
        except ValueError:raise ValueError('artifact length unavailable') from None
        if length!=meta['size']:raise ValueError('artifact length mismatch')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        digest=hashlib.sha256();git=hashlib.sha1(b'blob '+str(length).encode()+b'\0') if meta['kind']=='git_blob' else None
        written=0;since_check=0
        with os.fdopen(fd,'wb') as out:
            while written<length:
                if time.monotonic()>=deadline:raise TimeoutError('download deadline')
                if since_check==0:headroom(written)
                chunk=response.read(min(CHUNK,length-written))
                if not chunk:raise ValueError('artifact truncated')
                written+=len(chunk);since_check+=len(chunk)
                if written>length:raise ValueError('artifact too large')
                digest.update(chunk)
                if git is not None:git.update(chunk)
                out.write(chunk)
                if since_check>=CHECK_INTERVAL:since_check=0
            if response.read(1):raise ValueError('artifact too large')
            out.flush();os.fsync(out.fileno())
    sha=digest.hexdigest()
    if meta.get('sha256') is not None and sha!=meta['sha256']:raise ValueError('artifact checksum mismatch')
    if git is not None and git.hexdigest()!=meta['git_blob_sha1']:raise ValueError('artifact git identity mismatch')
    return {'size':written,'sha256':sha}


def download_selected():
    """Download the user-selected public artifact; leave failures explicit.

    Incomplete `model-9b` is preserved and blocks another attempt; no existing
    file or user artifact is overwritten or deleted. The returned manifest is
    task-owned, not committed runtime evidence or permission to infer.
    """
    from baseline.launch_guard import _read
    started=time.monotonic();deadline=started+1800
    decision=integrity.REPO_ROOT/'docs/decisions/F03-T04-local-model-v1.md'
    if hashlib.sha256(_read(decision,32768)).hexdigest()!=LOCAL_CHOICE_SHA256:
        raise RuntimeError('local user choice does not match reviewed scope')
    raw=_read(IDENTITY,131072);identity=json.loads(raw)
    plan=integrity.local_download_preflight(identity,scratch_reserve=SCRATCH_RESERVE)
    if time.monotonic()>=deadline:raise TimeoutError('download deadline before start')
    run_id=secrets.token_hex(16);status_path=TASK_ROOT/('download-'+run_id+'.json')
    report={'run_id':run_id,'status':'interrupted','model':integrity.MODEL,'revision':integrity.REVISION,
            'files_complete':0,'bytes_complete':0,'wall_seconds':None,'gpu_seconds':None,'paid_amount':None,
            'cache':'direct streaming, no hub cache','preflight':plan,'error_type':None}
    files={};completed=0;total=plan['model_artifact_bytes']
    try:
        MODEL_ROOT.mkdir(mode=0o700,exist_ok=False)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),ScopedRedirect())
        for name in sorted(identity['files']):
            meta=identity['files'][name];partial=MODEL_ROOT/(name+'.partial');target=MODEL_ROOT/name
            def check(written):
                remaining=total-completed-written
                integrity.require_local_headroom(remaining+SCRATCH_RESERVE)
            url='https://huggingface.co/'+integrity.MODEL+'/resolve/'+integrity.REVISION+'/'+urllib.parse.quote(name,safe='')
            result=_download_file(opener,url,partial,meta,deadline,check)
            # link is exclusive: it never overwrites a previously existing file.
            os.link(partial,target,follow_symlinks=False);partial.unlink()
            files[name]=result;completed+=result['size'];report['files_complete']+=1;report['bytes_complete']=completed
        manifest={'model':integrity.MODEL,'revision':integrity.REVISION,'files':files}
        integrity.verify_9b(MODEL_ROOT,manifest)
        manifest_path=TASK_ROOT/('local-runtime-manifest-'+run_id+'.json')
        fd=os.open(manifest_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as out:
            json.dump(manifest,out,sort_keys=True,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
        report['status']='verified_artifacts';report['manifest_path']=str(manifest_path)
        report['runtime_reviewed']=False;report['inference_authorized']=False
        return report
    except BaseException as exc:
        report['status']='failed';report['error_type']=type(exc).__name__
        raise
    finally:
        report['wall_seconds']=time.monotonic()-started
        try:
            fd=os.open(status_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as out:
                json.dump(report,out,sort_keys=True,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
        except OSError:pass
