"""Javac-bound P 0.2 importer for a single no-argument scalar/text entry."""
import json
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from .codec import fail
from .schema_v02 import validate
from .values_v02 import Text

def import_java(source,filename,*,java=None,program_id=None,timeout=20):
    if not isinstance(source,str): fail('INVALID_FORMAT','Java source')
    try: raw=source.encode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','Java source Unicode')
    if len(raw)>1024*1024: fail('RESOURCE_LIMIT','source size')
    if not isinstance(filename,str) or not re.fullmatch(r'[A-Za-z_$][A-Za-z0-9_$]*\.java',filename): fail('INVALID_FORMAT','Java filename')
    exe=java or shutil.which('java')
    if not exe: fail('UNSUPPORTED_FEATURE','JDK 21 unavailable')
    helper=Path(__file__).parent/'java'/'Extract.java'
    try: done=subprocess.run([exe,'--source','21',str(helper),filename,'v02'],input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','javac deadline')
    except OSError: fail('UNSUPPORTED_FEATURE','JDK unavailable')
    if done.returncode:
        message=done.stderr.decode('utf-8','replace')
        fail('UNSUPPORTED_FEATURE',message.split('UNSUPPORTED_FEATURE:',1)[1].strip()[:256] if 'UNSUPPORTED_FEATURE:' in message else 'JDK extraction failed')
    if len(done.stdout)>8*1024*1024: fail('RESOURCE_LIMIT','extractor output')
    try: parsed=json.loads(done.stdout)
    except (ValueError,UnicodeError): fail('INVALID_FORMAT','extractor response')
    methods=parsed.get('methods',[])
    if len(methods)!=1 or not methods[0]['public'] or methods[0]['params']: fail('UNSUPPORTED_FEATURE','one public no-argument method required')
    issued=set()
    def ident():
        while True:
            value=secrets.token_hex(16)
            if value!='0'*32 and value not in issued: issued.add(value);return value
    if program_id is None: program_id=ident()
    elif not isinstance(program_id,str) or not re.fullmatch(r'(?!0{32}$)[0-9a-f]{32}',program_id): fail('INVALID_FORMAT','program ID')
    else: issued.add(program_id)
    revision=ident(); mapping={'int':'i32','long':'i64','boolean':'bool','java.lang.String':'text'}
    def expression(x,region,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','expression depth')
        kind=x['kind'];typ=mapping[x['type']]
        if kind=='literal':
            result=ident()
            if typ=='text': region.append({'op':'text','id':result,'units':list(Text.from_string(x['value']).units)})
            else: region.append({'op':'const','id':result,'type':{'kind':typ},'value':x['value']=='true' if typ=='bool' else x['value']})
            return result,typ
        if kind=='binary':
            left,lt=expression(x['left'],region,depth+1);right,rt=expression(x['right'],region,depth+1)
            if lt!=rt: fail('UNSUPPORTED_FEATURE','Java conversion')
            op='concat' if typ=='text' and x['op']=='add' else x['op'];result=ident();region.append({'op':op,'id':result,'left':left,'right':right});return result,typ
        if kind=='length':
            text,t=expression(x['text'],region,depth+1)
            if t!='text': fail('INVALID_PROGRAM','text receiver')
            result=ident();region.append({'op':'length','id':result,'text':text});return result,'i32'
        fail('UNSUPPORTED_FEATURE','Java 0.2 expression')
    def statement(node,depth=0):
        if depth>64: fail('RESOURCE_LIMIT','control depth')
        region=[]
        if node['kind']=='return':
            value,_=expression(node['expression'],region);region.append({'op':'return','value':value})
        elif node['kind']=='if':
            condition,t=expression(node['condition'],region)
            if t!='bool': fail('INVALID_PROGRAM','condition type')
            region.append({'op':'if','condition':condition,'then':statement(node['then'],depth+1),'else':statement(node['else'],depth+1)})
        else: fail('UNSUPPORTED_FEATURE','Java 0.2 statement')
        return region
    program={'programId':program_id,'revision':revision,'classes':[],'instructions':statement(methods[0]['body'])}
    return validate(program)
