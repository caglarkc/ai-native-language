"""Experimental typed block graph; deliberately not the F02 wire format."""
import re
from prototype.core import Invalid,_name,OBJECT_METHODS,MAX_NODES

ID=re.compile(r'(?!0{32})[0-9a-f]{32}\Z')
TYPES={'i32','bool'}
BINARY={'add','sub','mul','div','rem','eq','lt'}


def validate(p):
    if not isinstance(p,dict) or set(p)!={'version','program_id','class','functions'} or type(p['version']) is not int or p['version']!=2:
        raise Invalid('Geçersiz PXP2 programı')
    _name(p['class']); ids=set();count=0
    def identifier(x):
        nonlocal count
        if not isinstance(x,str) or not ID.fullmatch(x) or x in ids:raise Invalid('Geçersiz veya yinelenen kimlik')
        ids.add(x);count+=1
        if count>MAX_NODES:raise Invalid('Grafik düğüm sınırı aşıldı')
    def typename(t):
        if not isinstance(t,str) or t not in TYPES:raise Invalid('Desteklenmeyen tip')
        return t
    identifier(p['program_id'])
    funcs=p['functions']
    if not isinstance(funcs,list) or len(funcs)>100:raise Invalid('Geçersiz fonksiyon listesi')
    signatures={};names=set()
    for f in funcs:
        if not isinstance(f,dict) or set(f)!={'id','name','params','returns','entry','blocks'}:raise Invalid('Geçersiz fonksiyon')
        identifier(f['id']);name=_name(f['name']);typename(f['returns'])
        if name in names or name in OBJECT_METHODS:raise Invalid('Fonksiyon adı çakışıyor')
        names.add(name)
        if not isinstance(f['params'],list) or len(f['params'])>32:raise Invalid('Geçersiz parametre listesi')
        paramnames=set()
        for x in f['params']:
            if not isinstance(x,dict) or set(x)!={'name','type'}:raise Invalid('Geçersiz parametre')
            n=_name(x['name']);typename(x['type'])
            if n in paramnames:raise Invalid('Yinelenen parametre')
            paramnames.add(n)
        signatures[f['id']]=([x['type'] for x in f['params']],f['returns'])
    for f in funcs:
        blocks=f['blocks']
        if not isinstance(blocks,list) or not blocks or len(blocks)>256:raise Invalid('Geçersiz blok listesi')
        byid={}
        for b in blocks:
            if not isinstance(b,dict) or set(b)!={'id','params','ops','term'}:raise Invalid('Geçersiz blok')
            identifier(b['id']);byid[b['id']]=b
            if not isinstance(b['params'],list) or len(b['params'])>64 or not isinstance(b['ops'],list) or len(b['ops'])>1024:raise Invalid('Geçersiz blok içeriği')
            for q in b['params']:
                if not isinstance(q,dict) or set(q)!={'id','type'}:raise Invalid('Geçersiz blok parametresi')
                identifier(q['id']);typename(q['type'])
        if not isinstance(f['entry'],str) or f['entry'] not in byid:raise Invalid('Giriş bloğu bulunamadı')
        if [x['type'] for x in byid[f['entry']]['params']]!=signatures[f['id']][0]:raise Invalid('Giriş imzası uyuşmuyor')
        edges={}; returns=0
        for b in blocks:
            scope={q['id']:q['type'] for q in b['params']};targets=[]
            def reference(value):
                if not isinstance(value,str) or value not in scope:raise Invalid('Tanımsız veya blok dışı değer')
                return scope[value]
            for op in b['ops']:
                if not isinstance(op,dict) or not isinstance(op.get('opcode'),str):raise Invalid('Geçersiz işlem')
                code=op['opcode'];identifier(op.get('id'));out=typename(op.get('type'))
                if code=='const' and set(op)=={'id','type','opcode','value'}:
                    v=op['value']
                    if not ((out=='i32' and type(v) is int and -(2**31)<=v<2**31) or (out=='bool' and type(v) is bool)):raise Invalid('Sabit tipi uyuşmuyor')
                elif code in BINARY and set(op)=={'id','type','opcode','inputs'}:
                    a=op['inputs']
                    if not isinstance(a,list) or len(a)!=2:raise Invalid('İşlem girdileri uyuşmuyor')
                    ta,tb=map(reference,a)
                    if code=='eq':valid=ta==tb and out=='bool'
                    elif code=='lt':valid=ta==tb=='i32' and out=='bool'
                    else:valid=ta==tb==out=='i32'
                    if not valid:raise Invalid('İşlem tipi uyuşmuyor')
                elif code=='call' and set(op)=={'id','type','opcode','callee','inputs'}:
                    callee=op['callee'];a=op['inputs']
                    if not isinstance(callee,str) or callee not in signatures or not isinstance(a,list):raise Invalid('Çağrı hedefi bulunamadı')
                    if [reference(x) for x in a]!=signatures[callee][0] or out!=signatures[callee][1]:raise Invalid('Çağrı imzası uyuşmuyor')
                else:raise Invalid('Desteklenmeyen işlem')
                scope[op['id']]=out
            term=b['term']
            if not isinstance(term,dict):raise Invalid('Blok sonlandırıcısı gerekli')
            identifier(term.get('id'));kind=term.get('kind')
            def edge(e):
                if not isinstance(e,dict) or set(e)!={'target','args'}:raise Invalid('Geçersiz dal')
                target=e['target'];args=e['args']
                if not isinstance(target,str) or target not in byid or not isinstance(args,list):raise Invalid('Dal hedefi bulunamadı')
                if [reference(x) for x in args]!=[x['type'] for x in byid[target]['params']]:raise Invalid('Dal imzası uyuşmuyor')
                targets.append(target)
            if kind=='return' and set(term)=={'id','kind','value'}:
                if reference(term['value'])!=f['returns']:raise Invalid('Dönüş tipi uyuşmuyor')
                returns+=1
            elif kind=='branch' and set(term)=={'id','kind','target','args'}:edge({'target':term['target'],'args':term['args']})
            elif kind=='cond_branch' and set(term)=={'id','kind','condition','if_true','if_false'}:
                if reference(term['condition'])!='bool':raise Invalid('Koşul bool olmalı')
                edge(term['if_true']);edge(term['if_false'])
            else:raise Invalid('Geçersiz blok sonlandırıcısı')
            edges[b['id']]=targets
        visited=set();pending=[f['entry']]
        while pending:
            current=pending.pop()
            if current not in visited:visited.add(current);pending.extend(edges[current])
        if visited!=set(byid) or not returns:raise Invalid('Erişilemeyen blok veya dönüş yok')
    return p


def emit(p):
    validate(p);funcs={f['id']:f for f in p['functions']};jtype={'i32':'int','bool':'boolean'}
    def v(identifier):return '_v_'+identifier
    def literal(value):
        if type(value) is bool:return 'true' if value else 'false'
        return str(value) if value!=-2147483648 else '(-2147483647 - 1)'
    lines=['public final class '+p['class']+' {']
    for f in p['functions']:
        blocks=f['blocks'];byid={b['id']:b for b in blocks};idx={b['id']:i for i,b in enumerate(blocks)}
        args=', '.join(jtype[x['type']]+' _arg'+str(i) for i,x in enumerate(f['params']))
        lines.append('    public static '+jtype[f['returns']]+' '+f['name']+'('+args+') {')
        entry=byid[f['entry']]
        for b in blocks:
            for q in b['params']:
                val=('_arg'+str(entry['params'].index(q))) if b['id']==f['entry'] else ('false' if q['type']=='bool' else '0')
                lines.append('        '+jtype[q['type']]+' '+v(q['id'])+' = '+val+';')
        lines.append('        int _pc = '+str(idx[f['entry']])+';')
        lines.append('        while (true) {')
        lines.append('            switch (_pc) {')
        def emit_edge(e,indent):
            target=byid[e['target']]
            for i,(q,a) in enumerate(zip(target['params'],e['args'])):lines.append(indent+jtype[q['type']]+' _tmp'+str(i)+' = '+v(a)+';')
            for i,q in enumerate(target['params']):lines.append(indent+v(q['id'])+' = _tmp'+str(i)+';')
            lines.append(indent+'_pc = '+str(idx[e['target']])+';')
            lines.append(indent+'continue;')
        for b in blocks:
            lines.append('                case '+str(idx[b['id']])+' -> {')
            for op in b['ops']:
                code=op['opcode'];inputs=op.get('inputs',[])
                if code=='const':value=literal(op['value'])
                elif code=='call':value=funcs[op['callee']]['name']+'('+', '.join(map(v,inputs))+')'
                else:value='('+v(inputs[0])+' '+{'add':'+','sub':'-','mul':'*','div':'/','rem':'%','eq':'==','lt':'<'}[code]+' '+v(inputs[1])+')'
                lines.append('                    '+jtype[op['type']]+' '+v(op['id'])+' = '+value+';')
            t=b['term']
            if t['kind']=='return':lines.append('                    return '+v(t['value'])+';')
            elif t['kind']=='branch':emit_edge({'target':t['target'],'args':t['args']},'                    ')
            else:
                lines.append('                    if ('+v(t['condition'])+') {');emit_edge(t['if_true'],'                        ')
                lines.append('                    } else {');emit_edge(t['if_false'],'                        ');lines.append('                    }')
            lines.append('                }')
        lines.append('                default -> throw null;')
        lines.append('            }');lines.append('        }');lines.append('    }')
    lines.append('}');return '\n'.join(lines)+'\n'
