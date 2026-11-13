"""Validate model-produced typed LST instructions before staging any edits."""
import json
import re

METHOD=re.compile(r'^[A-Za-z_$][A-Za-z0-9_$]*$')


def validate(text, locators):
    if not isinstance(text,str) or len(text.encode('utf-8'))>1048576: raise ValueError('invalid output size')
    try: obj=json.loads(text,object_pairs_hook=_unique)
    except (json.JSONDecodeError,RecursionError) as e: raise ValueError('invalid JSON') from e
    if not isinstance(obj,dict) or set(obj)!={'operations'} or not isinstance(obj['operations'],list) or not 1<=len(obj['operations'])<=16:
        raise ValueError('invalid operations')
    allowed={'replace_body':'method','replace_statement':'statement','add_method':'class'}
    seen=set(); result=[]
    for op in obj['operations']:
        if not isinstance(op,dict): raise ValueError('invalid operation')
        kind=op.get('kind')
        if kind not in allowed: raise ValueError('unsupported operation')
        fields={'kind','file','class','method','parameters','node_sha256','snippet'} | ({'index'} if kind=='replace_statement' else set())
        if set(op)!=fields: raise ValueError('invalid operation fields')
        if not isinstance(op['method'],str) or not METHOD.fullmatch(op['method']): raise ValueError('invalid method')
        if not isinstance(op['snippet'],str) or not op['snippet'].strip() or len(op['snippet'].encode('utf-8'))>65536: raise ValueError('invalid snippet')
        if kind=='add_method':
            if op['parameters'] is not None: raise ValueError('class locator has no parameters')
            method=None; params=None; index=None
        else:
            if not isinstance(op['parameters'],str): raise ValueError('invalid parameters')
            method=op['method']; params=op['parameters']; index=op.get('index')
            if kind=='replace_statement' and (type(index) is not int or index<0): raise ValueError('invalid index')
        target={'file':op['file'],'kind':allowed[kind],'class':op['class'],'method':method,
                'parameters':params,'index':index,'node_sha256':op['node_sha256']}
        if target not in locators: raise ValueError('unknown or stale typed locator')
        key=(op['file'],op['kind'],op['class'],op['method'],op['parameters'],op.get('index'))
        if key in seen: raise ValueError('duplicate operation')
        seen.add(key); result.append(dict(op))
    return result


def _unique(pairs):
    out={}
    for key,value in pairs:
        if key in out: raise ValueError('duplicate JSON key')
        out[key]=value
    return out
