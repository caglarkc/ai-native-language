"""Experimental Java 21 lowering for a primitive P/0.2 region subset.

Objects, Unicode scalar strings and effects are explicitly rejected. The
result carries a completion and an empty event list, not a general Java ABI.
"""
from .codec import fail
from .schema_v02 import materialize
from .values_v02 import Type


def emit_java(program):
    classes, instructions = materialize(program)
    if classes: fail('UNSUPPORTED_FEATURE', 'Java 0.2 class definitions')
    functions = {op['id']: op for op in instructions if op['op'] == 'function'}
    inputs = [op for op in instructions if op['op'] == 'input']
    names = {'bool':'boolean', 'i32':'int', 'i64':'long', 'text':'String', 'unit':'void'}

    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE', 'Java 0.2 value type')
        return names[t.kind]
    def v(key): return '_v' + key
    def terminal(region):
        if not region: return False
        op=region[-1]
        return op['op'] in ('return','returnUnit') or (op['op']=='if' and terminal(op['then']) and terminal(op['else']))
    counter=0
    def lower(region, scope, indent, *, top=False, required=False, allow_return=True):
        nonlocal counter
        emitted=[]
        for index, op in enumerate(region):
            kind=op['op']
            if kind in ('function', 'input'):
                if not top: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type']; typename(op['type'])
                continue
            if kind in ('return', 'returnUnit'):
                if not allow_return: fail('UNSUPPORTED_FEATURE', 'Java 0.2 return in loop or CFG')
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nonterminal return')
                emitted.append(indent + ('return ' + v(op['value']) + ';' if kind=='return' else 'return null;' if top else 'return;'))
                continue
            if kind=='if':
                both=terminal(op['then']) and terminal(op['else'])
                if both and index != len(region)-1: fail('UNSUPPORTED_FEATURE','Java 0.2 unreachable continuation')
                emitted.append(indent+'if ('+v(op['condition'])+') {')
                emitted.extend(lower(op['then'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'} else {')
                emitted.extend(lower(op['else'],dict(scope),indent+'  ',top=top,allow_return=allow_return))
                emitted.append(indent+'}')
                continue
            if kind=='loop':
                local=dict(scope); counter+=1; uid=str(counter)
                for item in op['state']:
                    t=scope[item['initial']]; local[item['id']]=t
                    emitted.append(indent+typename(t)+' '+v(item['id'])+' = '+v(item['initial'])+';')
                emitted.append(indent+'while (true) {')
                emitted.extend(lower(op['condition'],local,indent+'  ',allow_return=False))
                emitted.append(indent+'  if (!'+v(op['test'])+') break;')
                body_scope=dict(local)
                emitted.extend(lower(op['body'],body_scope,indent+'  ',allow_return=False))
                for i,(item,value) in enumerate(zip(op['state'],op['next'])):
                    emitted.append(indent+'  '+typename(local[item['id']])+' _next'+uid+'_'+str(i)+' = '+v(value)+';')
                for i,item in enumerate(op['state']): emitted.append(indent+'  '+v(item['id'])+' = _next'+uid+'_'+str(i)+';')
                emitted.append(indent+'}')
                for item in op['state']:
                    t=local[item['id']];scope[item['result']]=t
                    emitted.append(indent+typename(t)+' '+v(item['result'])+' = '+v(item['id'])+';')
                continue
            if kind in ('cfg','cfgUnit'):
                counter+=1; uid=str(counter); blocks={b['id']:b for b in op['blocks']}
                numbers={b['id']:i for i,b in enumerate(op['blocks'])}
                for block in op['blocks']:
                    for param in block['params']:
                        typ=typename(param['type']); default='false' if typ=='boolean' else 'null' if typ=='String' else '0'
                        emitted.append(indent+typ+' '+v(param['id'])+' = '+default+';')
                if kind=='cfg':
                    typ=typename(op['type']);default='false' if typ=='boolean' else 'null' if typ=='String' else '0'
                    emitted.append(indent+typ+' '+v(op['id'])+' = '+default+';')
                def edge(target,args,level):
                    params=blocks[target]['params']; lines=[]
                    # Temporary values make block argument assignment simultaneous.
                    for i,(param,arg) in enumerate(zip(params,args)):
                        lines.append(level+typename(param['type'])+' _edge'+uid+'_'+str(i)+' = '+v(arg)+';')
                    for i,param in enumerate(params): lines.append(level+v(param['id'])+' = _edge'+uid+'_'+str(i)+';')
                    lines.append(level+'_pc'+uid+' = '+str(numbers[target])+';')
                    lines.append(level+'continue _cfg'+uid+';')
                    return lines
                for param,arg in zip(blocks[op['entry']]['params'],op['args']):
                    emitted.append(indent+v(param['id'])+' = '+v(arg)+';')
                emitted.append(indent+'int _pc'+uid+' = '+str(numbers[op['entry']])+';')
                emitted.append(indent+'_cfg'+uid+': while (true) {')
                emitted.append(indent+'  switch (_pc'+uid+') {')
                for block in op['blocks']:
                    local=dict(scope);local.update({p['id']:p['type'] for p in block['params']})
                    emitted.append(indent+'    case '+str(numbers[block['id']])+': {')
                    emitted.extend(lower(block['body'],local,indent+'      ',allow_return=False))
                    term=block['term'];level=indent+'      '
                    if term['kind']=='yield': emitted.extend([level+v(op['id'])+' = '+v(term['value'])+';',level+'break _cfg'+uid+';'])
                    elif term['kind']=='yieldUnit': emitted.append(level+'break _cfg'+uid+';')
                    elif term['kind']=='jump': emitted.extend(edge(term['target'],term['args'],level))
                    else:
                        emitted.append(level+'if ('+v(term['condition'])+') {')
                        emitted.extend(edge(term['trueTarget'],term['trueArgs'],level+'  '))
                        emitted.append(level+'} else {')
                        emitted.extend(edge(term['falseTarget'],term['falseArgs'],level+'  '))
                        emitted.append(level+'}')
                    emitted.append(indent+'    }')
                emitted.extend([indent+'    default: throw new IllegalStateException("invalid CFG program counter");',indent+'  }',indent+'}'])
                if kind=='cfg': scope[op['id']]=op['type']
                continue
            if kind=='const':
                t=op['type']; typ=typename(t)
                if t.kind=='unit': fail('UNSUPPORTED_FEATURE', 'Java 0.2 constant')
                value=op['value']
                expression='null' if t.kind=='text' else ('true' if value else 'false') if t.kind=='bool' else ('Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('Integer.MIN_VALUE' if value==-(1<<31) else str(value))
            elif kind=='text':
                t=Type('text');typ='String'
                expression='new String(new char[]{'+', '.join('(char)'+str(x) for x in op['units'])+'})'
            elif kind=='concat': t=Type('text');typ='String';expression='_concat('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='length': t=Type('i32');typ='int';expression=v(op['text'])+'.length()'
            elif kind=='charAt': t=Type('i32');typ='int';expression='(int) '+v(op['text'])+'.charAt('+v(op['index'])+')'
            elif kind=='codePointLength': t=Type('i32');typ='int';expression='_codePointLength('+v(op['text'])+')'
            elif kind=='codePointAt': t=Type('text');typ='String';expression='_codePointAt('+v(op['text'])+', '+v(op['index'])+')'
            elif kind=='textEquals': t=Type('bool');typ='boolean';expression='_textEquals('+v(op['left'])+', '+v(op['right'])+')'
            elif kind=='not': t=Type('bool');typ='boolean';expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand)
                if operand.kind=='unit': fail('UNSUPPORTED_FEATURE','Java 0.2 binary operand')
                t=Type('bool') if kind in ('eq','lt') else operand;typ=typename(t)
                expression=('java.util.Objects.equals('+v(op['left'])+', '+v(op['right'])+')') if kind=='eq' and operand.kind=='text' else v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','div':'/','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                fn=functions[op['callee']];t=fn['returns'];typename(t)
                expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': emitted.append(indent+expression+';');continue
                typ=typename(t)
            else: fail('UNSUPPORTED_FEATURE','Java 0.2 operation '+kind)
            scope[op['id']]=t;emitted.append(indent+typ+' '+v(op['id'])+' = '+expression+';')
        if required and not terminal(region):
            fail('UNSUPPORTED_FEATURE','Java 0.2 explicit terminal return required')
        return emitted

    lines=['public final class Program {', '  private Program() {}',
           '  public record Result(String kind, Object value, java.util.List<Object> events) {}',
           '  private static String _concat(String a, String b) { if ((long)a.length()+b.length()>1000000) throw new IllegalStateException("RESOURCE_LIMIT"); return a+b; }',
           '  private static boolean _textEquals(String a, String b) { return a.equals(b); }',
           '  private static int _codePointLength(String s) { return s.codePointCount(0,s.length()); }',
           '  private static String _codePointAt(String s, int i) { if (i < 0 || i >= s.codePointCount(0,s.length())) throw new StringIndexOutOfBoundsException(); int offset=s.offsetByCodePoints(0,i); return s.substring(offset,offset+Character.charCount(s.codePointAt(offset))); }']
    for fn in functions.values():
        result=typename(fn['returns']); params=[];scope={}
        for param in fn['params']:
            scope[param['id']]=param['type'];params.append(typename(param['type'])+' '+v(param['id']))
        lines.append('  private static '+result+' _f'+fn['id']+'('+', '.join(params)+') {')
        lines.extend(lower(fn['body'],scope,'    ',required=True));lines.append('  }')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs]
    values=', '.join(v(op['id']) for op in inputs)
    lines.append('  private static Object _execute('+', '.join(args)+') {')
    lines.extend(lower(instructions,{},'    ',top=True,required=True));lines.append('  }')
    lines.append('  public static Result run('+', '.join(args)+') {')
    for op in inputs:
        if op['type'].kind=='text':
            arg=v(op['id']); condition=(arg+' != null && ' if op['type'].nullable else '')+arg+'.length() > 1000000'
            if not op['type'].nullable: condition=arg+' == null || '+condition
            lines.append('    if ('+condition+') throw new IllegalArgumentException("invalid text input");')
    lines.extend(['    try { return new Result("return", _execute('+values+'), java.util.List.of()); }',
                  '    catch (ArithmeticException | NullPointerException | StringIndexOutOfBoundsException error) { return new Result("throw", error.getClass().getName(), java.util.List.of()); }',
                  '  }', '}'])
    return '\n'.join(lines)+'\n'
