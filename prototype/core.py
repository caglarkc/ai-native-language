"""Small typed expression graph, binary storage, guarded edits and Java emission.

Prototype subset only: JSON graph nodes are encoded in a checksummed binary
container, not the planned F02 codec. It never stores source text as P.
"""
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import tempfile

MAGIC=b'PXP1'; MAGIC2=b'PXP2'; MAX_BYTES=1_000_000; MAX_NODES=4096; MAX_DEPTH=32
# Deliberate Java-compatible subset: ASCII and Turkish alphabetic characters.
IDENT=re.compile(r'[A-Za-z_çğıöşüÇĞİÖŞÜ][A-Za-z0-9_çğıöşüÇĞİÖŞÜ]{0,63}\Z')
KEYWORDS=set('_ abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for goto if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null var record sealed permits yield'.split())
OPS={'+','-','*','/','%'}
OBJECT_METHODS={'getClass','hashCode','equals','clone','toString','notify','notifyAll','wait','finalize'}

class Invalid(ValueError):pass

def _object(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise Invalid('Yinelenen JSON alanı')
        out[k]=v
    return out

def parse(raw):
    if not isinstance(raw,(str,bytes)) or len(raw)>MAX_BYTES:raise Invalid('Girdi çok büyük')
    try:return json.loads(raw,object_pairs_hook=_object,parse_constant=lambda _: (_ for _ in ()).throw(Invalid('Geçersiz sayı')))
    except (ValueError,UnicodeError,RecursionError) as e:raise Invalid('Geçersiz JSON') from e

def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def _name(value):
    if not isinstance(value,str) or not IDENT.fullmatch(value) or value in KEYWORDS:raise Invalid('Geçersiz Java adı')
    return value

def validate(program):
    if isinstance(program,dict) and type(program.get('version')) is int and program['version']==2:
        from prototype.graph import validate as validate_graph
        return validate_graph(program)
    if not isinstance(program,dict) or set(program)!={'version','class','functions'} or type(program['version']) is not int or program['version']!=1:raise Invalid('Geçersiz program alanları')
    _name(program['class']);functions=program['functions']
    if not isinstance(functions,list) or len(functions)>100:raise Invalid('Geçersiz fonksiyon listesi')
    seen=set();count=0
    def expr(node,scope,depth):
        nonlocal count
        count+=1
        if count>MAX_NODES or depth>MAX_DEPTH:raise Invalid('Grafik sınırı aşıldı')
        if not isinstance(node,dict) or not isinstance(node.get('kind'),str):raise Invalid('Geçersiz ifade')
        kind=node['kind']
        if kind=='int' and set(node)=={'kind','value'}:
            if type(node['value']) is not int or not -(2**31)<=node['value']<2**31:raise Invalid('int aralık dışında')
        elif kind=='var' and set(node)=={'kind','name'}:
            if _name(node['name']) not in scope:raise Invalid('Tanımsız değişken')
        elif kind=='binary' and set(node)=={'kind','op','left','right'}:
            if not isinstance(node['op'],str) or node['op'] not in OPS:raise Invalid('Desteklenmeyen işlem')
            expr(node['left'],scope,depth+1);expr(node['right'],scope,depth+1)
        else:raise Invalid('Desteklenmeyen ifade')
    for fn in functions:
        if not isinstance(fn,dict) or set(fn)!={'name','params','body'}:raise Invalid('Geçersiz fonksiyon')
        name=_name(fn['name'])
        if name in OBJECT_METHODS:raise Invalid('Bu fonksiyon adı Java Object ile çakışıyor')
        if name in seen:raise Invalid('Yinelenen fonksiyon')
        seen.add(name);params=fn['params'];body=fn['body']
        if not isinstance(params,list) or len(params)>32 or not isinstance(body,list) or not 1<=len(body)<=256:raise Invalid('Geçersiz fonksiyon gövdesi')
        scope=set()
        for p in params:
            if not isinstance(p,dict) or set(p)!={'name','type'} or p['type']!='i32':raise Invalid('Yalnız i32 parametre desteklenir')
            n=_name(p['name'])
            if n in scope:raise Invalid('Yinelenen parametre')
            scope.add(n)
        for i,stmt in enumerate(body):
            count+=1
            if count>MAX_NODES or not isinstance(stmt,dict):raise Invalid('Geçersiz ifade listesi')
            kind=stmt.get('kind')
            if kind=='let' and set(stmt)=={'kind','name','value'} and i<len(body)-1:
                n=_name(stmt['name'])
                if n in scope:raise Invalid('Yinelenen değişken')
                expr(stmt['value'],scope,1);scope.add(n)
            elif kind=='return' and set(stmt)=={'kind','value'} and i==len(body)-1:expr(stmt['value'],scope,1)
            else:raise Invalid('Son ifade return olmalı')
    return program

def encode(program):
    data=canonical(validate(program))
    if len(data)>MAX_BYTES:raise Invalid('Program çok büyük')
    return (MAGIC2 if program['version']==2 else MAGIC)+struct.pack('>I',len(data))+hashlib.sha256(data).digest()+data

def decode(blob):
    if not isinstance(blob,bytes) or len(blob)<40 or len(blob)>MAX_BYTES+40 or blob[:4] not in (MAGIC,MAGIC2):raise Invalid('Geçersiz program paketi')
    length=struct.unpack('>I',blob[4:8])[0];data=blob[40:]
    if length!=len(data) or hashlib.sha256(data).digest()!=blob[8:40]:raise Invalid('Program bütünlüğü bozuk')
    obj=validate(parse(data))
    if (blob[:4]==MAGIC2)!=(obj['version']==2):raise Invalid('Program sürümü ile paket uyuşmuyor')
    if canonical(obj)!=data:raise Invalid('Kanonik olmayan program')
    return obj

def revision(program):return hashlib.sha256(encode(program)).hexdigest()

def emit(program):
    validate(program)
    if program['version']==2:
        from prototype.graph import emit as emit_graph
        return emit_graph(program)
    def e(n):
        if n['kind']=='int':return str(n['value']) if n['value']!=-2147483648 else '(-2147483647 - 1)'
        if n['kind']=='var':return n['name']
        return '('+e(n['left'])+' '+n['op']+' '+e(n['right'])+')'
    lines=['public final class '+program['class']+' {']
    for fn in program['functions']:
        params=', '.join('int '+p['name'] for p in fn['params'])
        lines.append('    public static int '+fn['name']+'('+params+') {')
        for s in fn['body']:
            lines.append('        '+('int '+s['name']+' = ' if s['kind']=='let' else 'return ')+e(s['value'])+';')
        lines.append('    }')
    lines.append('}')
    return '\n'.join(lines)+'\n'

def proposed(program,proposal):
    if not isinstance(proposal,dict) or set(proposal)!={'base_revision','kind','program'} or proposal['kind']!='replaceProgram':raise Invalid('Geçersiz öneri')
    if proposal['base_revision']!=revision(program):raise Invalid('Başlangıç revizyonu değişmiş')
    updated=validate(proposal['program'])
    if updated['version']!=program['version']:raise Invalid('Program sürümü değiştirilemez')
    if updated['version']==2 and updated['program_id']!=program['program_id']:raise Invalid('Program kimliği değiştirilemez')
    return copy.deepcopy(updated)

def _atomic_write(path,data,*,exclusive=False):
    path=Path(path)
    if path.is_symlink() or (exclusive and path.exists()):raise Invalid('Hedef mevcut veya bağlantı')
    fd,tmp=tempfile.mkstemp(prefix='.prototype-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        if exclusive:
            os.link(tmp,path);os.unlink(tmp)
        else:os.replace(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def read_program(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise Invalid('Program dosyası bulunamadı')
    with path.open('rb') as f:blob=f.read(MAX_BYTES+41)
    return decode(blob)

def apply(path,proposal):
    path=Path(path);lock=path.with_name(path.name+'.lock')
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX);program=read_program(path);new=proposed(program,proposal)
        _atomic_write(path,encode(new));return new
    finally:os.close(fd)
