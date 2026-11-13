"""Two-call public-issue experiment; invoked only after explicit FIFO handoff."""
import hashlib
import json
import os
import re
from pathlib import Path
import secrets
import time
import urllib.error
import urllib.request
from prototype import core, provider
from experiments.eo68 import adapter, sandbox

LIMIT=16000
TASK=sandbox.TASK
REV='bd1b5dbffd4e30466bcfe1f0bef43ae2386c708f'
REQUEST='Düzelt: Edge.compareTo, ağırlıkları taşma olmadan doğru sıralasın. Yalnız bu metot değişsin; null davranışı korunsun.'
FORMATS={
 'diff':'Return only a unified diff with exact headers --- a/kruskal.java and +++ b/kruskal.java. Hunk header line numbers must identify the actual original lines. Old and new hunk counts must exactly count context plus removed or added lines, respectively; all context and removed lines must exactly match the source. Modify only the compareTo body.',
 'graph':'Return only JSON {"base_revision":"<supplied base_revision>","kind":"replaceProgram","program":<complete graph object>}. Modify only compare(left:i32,right:i32)->i32 in the supplied PXP2 graph; the bridge assigns left=this.weight and right=compareEdge.weight and replaces only the compareTo body. Every node ID must be a unique nonzero 32-digit lowercase hexadecimal ID. A const value must match its declared i32 or bool type. Operations and terminators may refer only to values available in the same block; use block parameters for values passed from other blocks.'}

def digest(data):return hashlib.sha256(data).hexdigest()
def write(path,data):
    path.write_bytes(data);return {'path':path.name,'sha256':digest(data),'bytes':len(data)}
def pack(source,issue,arm):
    graph=adapter.original_graph(source)
    common={'issue_url':'https://github.com/objectionary/eo-graphs/issues/68','revision':REV,
            'file':'src/java/kruskal/kruskal.java','issue':issue,'source':source.decode('utf-8'),
            'request':REQUEST,'program':graph,'base_revision':core.revision(graph),
            'bridge':'Original compare(left,right) represents this.weight - compareEdge.weight; wrapper reads both fields and preserves null behavior.'}
    system=provider.SYSTEM_V2.replace('Return only JSON {"base_revision":revision,"kind":"replaceProgram","program":graph}. ', '').replace(' No Java source or markdown.', '')+'\nBoth arms receive this graph schema, original source, and bridge. The issue is public and may disclose a solution.\n'+FORMATS[arm]
    payload={'model':provider.NVIDIA_MODEL,'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(common,ensure_ascii=False,separators=(',',':'))}], 'stream':False,'max_tokens':2048,'reasoning_effort':'none'}
    data=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode()
    if len(data)>LIMIT:raise ValueError('request exceeds 16000 bytes')
    return data

def usage(u):
    if not isinstance(u,dict):u={}
    def integer(obj,key):
        x=obj.get(key) if isinstance(obj,dict) else None
        return x if type(x) is int and x>=0 else None
    return {'prompt_tokens':integer(u,'prompt_tokens'),'completion_tokens':integer(u,'completion_tokens'),
            'total_tokens':integer(u,'total_tokens'),'reasoning_tokens':integer(u.get('completion_tokens_details'),'reasoning_tokens'),
            'cached_tokens':integer(u.get('prompt_tokens_details'),'cached_tokens')}

def request(key,data):
    req=urllib.request.Request(provider.NVIDIA_URL,data=data,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json'},method='POST')
    try:
        with urllib.request.build_opener(provider.NoRedirect).open(req,timeout=180) as response:raw=response.read(core.MAX_BYTES+1)
    except urllib.error.HTTPError as e:
        code=e.code;e.close();return None,{'kind':'http','status':code}
    except (OSError,TimeoutError,ValueError):return None,{'kind':'transport'}
    if len(raw)>core.MAX_BYTES:return None,{'kind':'response_too_large'}
    if key.encode() in raw:return None,{'kind':'secret_in_response'}
    return raw,None

def run_arm(arm,key,source,issue,out,deadline):
    start=time.monotonic();phases={};result={'arm':arm,'status':'interrupted','usage':usage(None),'source_fallback':arm=='graph'}
    try:
        t=time.monotonic();data=pack(source,issue,arm);phases['conversion']=time.monotonic()-t
        result['request']=write(out/'request.json',data);result['original_graph']=write(out/'original.pxp2',core.encode(adapter.original_graph(source)))
        if deadline-time.monotonic()<240:result['status']='budget_not_started';return result
        t=time.monotonic();raw,error=request(key,data);phases['model']=time.monotonic()-t
        if error:result['status']='provider_'+error['kind'];result['http_status']=error.get('status');return result
        result['response']=write(out/'response.json',raw)
        try:
            env=core.parse(raw);result['usage']=usage(env.get('usage'));choices=env['choices']
            if not isinstance(choices,list) or len(choices)!=1:raise ValueError()
            choice=choices[0];reason=choice['finish_reason'];content=choice['message']['content']
            result['finish_reason']=reason
            if reason!='stop' or not isinstance(content,str):result['status']='model_'+str(reason) if reason in ('length','stop') else 'invalid_envelope';return result
        except (core.Invalid,KeyError,TypeError,ValueError):result['status']='invalid_envelope';return result
        t=time.monotonic()
        try:
            if arm=='diff':candidate=adapter.diff_apply(source,content)
            else:
                proposal=core.parse(content);updated=core.proposed(adapter.original_graph(source),proposal)
                candidate=adapter.integrate(source,proposal)
                result['updated_graph']=write(out/'updated.pxp2',core.encode(updated))
        except (core.Invalid,ValueError,TypeError):result['status']='invalid_proposal';return result
        phases['application']=time.monotonic()-t
        result['candidate']=write(out/'candidate.java',candidate)
        t=time.monotonic();check=sandbox.run(candidate,out/'check');phases['compile_tests']=time.monotonic()-t
        result['status']='passed' if check['status']=='pass' else check['status']
        for k in ('compile','run'):
            c=check[k]
            result[k]=None if c is None else {x:c[x] for x in ('exit','wall','timeout','failure')}
        return result
    except Exception:
        result['status']='internal_error';return result
    finally:
        result['phase_seconds']=phases;result['total_wall_seconds']=time.monotonic()-start
        write(out/'result.json',json.dumps(result,indent=2,sort_keys=True).encode()+b'\n')

def execute(key):
    source=(TASK/'kruskal.java').read_bytes();issue=(TASK/'issue.txt').read_text()
    adapter.parts(source)
    if digest(issue.encode())!='6fedd07836872b4831a620ad9bf76f2fd5817a20f5cc556e3320353a65dcdd05':raise ValueError('issue hash mismatch')
    if digest((TASK/'LICENSE.txt').read_bytes())!='e50453a592fd1e0a99d6daeb0fe6b35d4be5a2c46edc5deb5ea58a169675b0bf':raise ValueError('license hash mismatch')
    root=TASK/('experiment-'+secrets.token_hex(8));root.mkdir(mode=0o700)
    experiment_start=time.monotonic();deadline=experiment_start+1800;results=[]
    preflight=root/'baseline';preflight.mkdir(mode=0o700)
    baseline=sandbox.run(source,preflight)
    output=baseline['run']['stdout'] if baseline['run'] else b''
    ready=(baseline['status']=='failed' and baseline['compile']['exit']==0 and baseline['run'] is not None
           and baseline['run']['exit']==0 and re.fullmatch(rb'[0-9a-f]{48}:[1-9][0-9]*\n',output) is not None)
    preflight_info={'baseline_expected_failure':ready,'wall_seconds':time.monotonic()-experiment_start}
    write(root/'preflight.json',json.dumps(preflight_info,sort_keys=True).encode()+b'\n')
    if not ready:
        print(json.dumps({'directory':str(root),'status':'preflight_failed'}),flush=True);return
    for arm in ('diff','graph'):
        out=root/arm;out.mkdir(mode=0o700);(out/'check').mkdir(mode=0o700)
        result=run_arm(arm,key,source,issue,out,deadline);results.append(result)
        if result.get('http_status') in (402,429):break
    prior=TASK/'experiment-634fd61c28cb510a'/'manifest.json'
    prior_bytes=prior.read_bytes()
    if digest(prior_bytes)!='1ee2febb5675950f38af2227203ffb8d7d2ed8b298a5eb0e1b17bbf4317d872c':raise ValueError('prior experiment mismatch')
    old=core.parse(prior_bytes)
    all_arms=old['arms']+results
    totals={k:sum(a['usage'][k] for a in all_arms) if all(type(a['usage'][k]) is int for a in all_arms) else None
            for k in ('prompt_tokens','completion_tokens','total_tokens','reasoning_tokens','cached_tokens')}
    manifest={'aggregate_usage':totals,'prior_manifest_sha256':digest(prior_bytes),'prior_arms':old['arms'],
              'combined_experiment_wall_seconds':old['experiment_wall_seconds']+time.monotonic()-experiment_start,
              'prior_setup_defect':'graph proposal wrapper fields were not explicitly enumerated',
              'revision':REV,'source_sha256':digest(source),'issue_sha256':digest(issue.encode()),'arms':results,'preflight':preflight_info,'experiment_wall_seconds':time.monotonic()-experiment_start,'repair_limit':0,'calls_per_arm':1,'free_endpoint_claim':'NVIDIA catalog; account billing not measured'}
    write(root/'manifest.json',json.dumps(manifest,indent=2,sort_keys=True).encode()+b'\n')
    print(json.dumps({'directory':str(root),'arms':[{'arm':r['arm'],'status':r['status'],'usage':r['usage'],'wall':r['total_wall_seconds']} for r in results]}),flush=True)
