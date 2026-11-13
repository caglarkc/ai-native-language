"""Read-only PR/head observation; never authorizes inference or sandbox use.

GitHub CLI returns an authenticated live PR view; it does not attest reviewer
independence, protocol approval, CI cost, or sandbox security. Those remain
separate gates. Commands fail closed rather than falling back to cached refs.
"""
import json
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
ORIGIN='https://github.com/caglarkc/ai-native-language.git'
PR='https://github.com/caglarkc/ai-native-language/pull/36'
BRANCH='feat/F03-T04-baselines'
SHA=re.compile(r'^[0-9a-f]{40}$')


def _run(command):
    result=subprocess.run(command,cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=20,check=True)
    return result.stdout


def observe():
    origin=_run(['git','remote','get-url','origin']).strip()
    head=_run(['git','rev-parse','HEAD']).strip()
    branch=_run(['git','branch','--show-current']).strip()
    dirty=bool(_run(['git','status','--porcelain=v1','--untracked-files=all']).strip())
    pr=json.loads(_run(['gh','pr','view','36','--json','url,state,headRefName,headRefOid,baseRefName']))
    if (origin!=ORIGIN or branch!=BRANCH or not SHA.fullmatch(head)
        or not isinstance(pr,dict) or set(pr)!={'url','state','headRefName','headRefOid','baseRefName'}
        or pr['url']!=PR or pr['headRefName']!=BRANCH or pr['baseRefName']!='main'
        or pr['state']!='OPEN' or not isinstance(pr['headRefOid'],str) or not SHA.fullmatch(pr['headRefOid'])):
        raise RuntimeError('unexpected repository or PR identity')
    return {'local_head':head,'remote_head':pr['headRefOid'],'clean_tracked_and_untracked':not dirty,
            'heads_match':head==pr['headRefOid'],'remote_review_verified':False,
            'sandbox_review_verified':False,'inference_authorized':False}


if __name__=='__main__':
    try: print(json.dumps(observe(),sort_keys=True))
    except (OSError,ValueError,subprocess.SubprocessError,RuntimeError) as exc:
        raise SystemExit('remote observation failed: '+type(exc).__name__) from exc
