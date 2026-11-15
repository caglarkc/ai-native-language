"""Experimental Java 21 lowering for the straight-line primitive P/0.2 subset.

Objects, text, regions, effects and control flow are explicitly rejected. The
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
    names = {'bool':'boolean', 'i32':'int', 'i64':'long', 'unit':'void'}

    def typename(t):
        if t.kind not in names: fail('UNSUPPORTED_FEATURE', 'Java 0.2 value type')
        return names[t.kind]
    def v(key): return '_v' + key
    def lower(region, scope, indent, *, top=False):
        emitted=[]
        for index, op in enumerate(region):
            kind=op['op']
            if kind in ('function', 'input'):
                if not top: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nested declaration')
                if kind=='input': scope[op['id']]=op['type']; typename(op['type'])
                continue
            if kind in ('return', 'returnUnit'):
                if index != len(region)-1: fail('UNSUPPORTED_FEATURE', 'Java 0.2 nonterminal return')
                emitted.append(indent + ('return ' + v(op['value']) + ';' if kind=='return' else 'return null;' if top else 'return;'))
                continue
            if kind=='const':
                t=op['type']; typ=typename(t)
                if t.kind=='unit': fail('UNSUPPORTED_FEATURE', 'Java 0.2 constant')
                value=op['value']
                expression=('true' if value else 'false') if t.kind=='bool' else ('Long.MIN_VALUE' if value==-(1<<63) else str(value)+'L') if t.kind=='i64' else ('Integer.MIN_VALUE' if value==-(1<<31) else str(value))
            elif kind=='not': t=Type('bool');typ='boolean';expression='!'+v(op['value'])
            elif kind in ('add','sub','mul','div','eq','lt'):
                operand=scope[op['left']];typename(operand)
                if operand.kind=='unit': fail('UNSUPPORTED_FEATURE','Java 0.2 binary operand')
                t=Type('bool') if kind in ('eq','lt') else operand;typ=typename(t)
                expression=v(op['left'])+' '+{'add':'+','sub':'-','mul':'*','div':'/','eq':'==','lt':'<'}[kind]+' '+v(op['right'])
            elif kind in ('call','callUnit'):
                fn=functions[op['callee']];t=fn['returns'];typename(t)
                expression='_f'+op['callee']+'('+', '.join(v(x) for x in op['args'])+')'
                if kind=='callUnit': emitted.append(indent+expression+';');continue
                typ=typename(t)
            else: fail('UNSUPPORTED_FEATURE','Java 0.2 operation '+kind)
            scope[op['id']]=t;emitted.append(indent+typ+' '+v(op['id'])+' = '+expression+';')
        if not region or region[-1]['op'] not in ('return','returnUnit'):
            fail('UNSUPPORTED_FEATURE','Java 0.2 explicit terminal return required')
        return emitted

    lines=['public final class Program {', '  private Program() {}',
           '  public record Result(String kind, Object value, java.util.List<Object> events) {}']
    for fn in functions.values():
        result=typename(fn['returns']); params=[];scope={}
        for param in fn['params']:
            scope[param['id']]=param['type'];params.append(typename(param['type'])+' '+v(param['id']))
        lines.append('  private static '+result+' _f'+fn['id']+'('+', '.join(params)+') {')
        lines.extend(lower(fn['body'],scope,'    '));lines.append('  }')
    args=[typename(op['type'])+' '+v(op['id']) for op in inputs]
    values=', '.join(v(op['id']) for op in inputs)
    lines.append('  private static Object _execute('+', '.join(args)+') {')
    lines.extend(lower(instructions,{},'    ',top=True));lines.append('  }')
    lines.extend(['  public static Result run('+', '.join(args)+') {',
                  '    try { return new Result("return", _execute('+values+'), java.util.List.of()); }',
                  '    catch (ArithmeticException error) { return new Result("throw", "java.lang.ArithmeticException", java.util.List.of()); }',
                  '  }', '}'])
    return '\n'.join(lines)+'\n'
