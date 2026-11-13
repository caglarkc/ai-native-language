"""Create model-visible DEV contexts without touching any oracle or hidden paths."""
import json
import re
from baseline.inputs import FILES, model_input

HASH=re.compile(r'^[0-9a-f]{64}$')
CLASS=re.compile(r'^[A-Za-z_$][A-Za-z0-9_.$]*$')
METHOD=re.compile(r'^[A-Za-z_$][A-Za-z0-9_$]*$')

SYSTEM_COMMON=('You are editing a Java 21 project. Complete the Turkish task using only the supplied task files. '
               'Do not change VisibleTest.java or PROMPT.md. Never invent tool results.')
SYSTEM_A=('Output only one unified diff using --- a/Filename.java and +++ b/Filename.java headers. '
          'Each @@ -old_start,old_count +new_start,new_count @@ header must use actual line numbers '
          'and exact counts; context and removed lines must match the supplied source exactly. '
          'Do not rename, delete or edit files outside the listed source filenames.')
SYSTEM_B=('Output only JSON {"operations":[...]}. Each operation has kind, file, class, method, '
          'parameters, node_sha256 and snippet; replace_statement also has index. '
          'Kinds: replace_body, replace_statement, add_method. Use the supplied exact typed locator and hash. '
          'New-file operations are unavailable in this DEV task set. Do not return whole existing files.')


def context(task,dev_dir,locators,arm):
    if arm not in ('A','B') or task not in FILES: raise ValueError('invalid task/arm')
    if not isinstance(locators,list) or len(locators)>4096: raise ValueError('invalid locators')
    clean=[]
    for rec in locators:
        if not isinstance(rec,dict) or set(rec)!={'file','kind','class','method','parameters','index','node_sha256'}:
            raise ValueError('invalid locator fields')
        if rec['file'] not in FILES[task] or rec['kind'] not in ('class','method','statement'):
            raise ValueError('invalid locator source')
        if not isinstance(rec['class'],str) or not CLASS.fullmatch(rec['class']) or not isinstance(rec['node_sha256'],str) or not HASH.fullmatch(rec['node_sha256']):
            raise ValueError('invalid locator identity')
        if rec['kind']=='class':
            if rec['method'] is not None or rec['parameters'] is not None or rec['index'] is not None: raise ValueError('invalid class locator')
        else:
            if not isinstance(rec['method'],str) or not METHOD.fullmatch(rec['method']) or not isinstance(rec['parameters'],str) or len(rec['parameters'])>1024:
                raise ValueError('invalid method locator')
            if rec['kind']=='method' and rec['index'] is not None: raise ValueError('invalid method index')
            if rec['kind']=='statement' and (type(rec['index']) is not int or not 0 <= rec['index'] < 4096): raise ValueError('invalid statement index')
        clean.append(dict(rec))
    visible=model_input(task,dev_dir)
    payload={'task':task,'files':visible,'typed_locators':clean}
    return [{'role':'system','content':SYSTEM_COMMON+' '+(SYSTEM_A if arm=='A' else SYSTEM_B)},
            {'role':'user','content':json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':'))}]


def inspect_records(task, outputs):
    """Convert trusted LstInspect output for each explicitly selected source."""
    if task not in FILES or not isinstance(outputs,dict) or set(outputs)!=set(FILES[task]):
        raise ValueError('incomplete source inspection')
    locators=[]; seen=set()
    for filename in FILES[task]:
        text=outputs[filename]
        if not isinstance(text,str) or len(text.encode('utf-8'))>1048576: raise ValueError('invalid inspection size')
        for row in text.splitlines():
            parts=row.split('\t')
            if parts[0]=='C' and len(parts)==3:
                item={'file':filename,'kind':'class','class':parts[1],'method':None,'parameters':None,'index':None,'node_sha256':parts[2]}
            elif parts[0]=='M' and len(parts)==5:
                item={'file':filename,'kind':'method','class':parts[1],'method':parts[2],'parameters':parts[3],'index':None,'node_sha256':parts[4]}
            elif parts[0]=='S' and len(parts)==6 and parts[4].isascii() and parts[4].isdigit():
                item={'file':filename,'kind':'statement','class':parts[1],'method':parts[2],'parameters':parts[3],'index':int(parts[4]),'node_sha256':parts[5]}
            else: raise ValueError('invalid inspection row')
            key=tuple(item.values())
            if key in seen: raise ValueError('duplicate inspection locator')
            seen.add(key); locators.append(item)
    return locators
