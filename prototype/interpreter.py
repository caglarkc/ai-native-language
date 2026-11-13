"""Bounded PXP2 evaluator for local synthetic checks, not a security sandbox."""
from prototype.core import Invalid
from prototype.graph import validate


def run(program,function_id,args,*,step_limit=1_000_000):
    validate(program)
    if type(step_limit) is not int or not 1<=step_limit<=1_000_000:raise Invalid('Geçersiz adım sınırı')
    funcs={f['id']:f for f in program['functions']};steps=0
    if function_id not in funcs or not isinstance(args,list):raise Invalid('Geçersiz çağrı')
    def tick():
        nonlocal steps
        steps+=1
        if steps>step_limit:raise Invalid('Yürütme adım sınırı aşıldı')
    def wrap(n):return ((n+2**31)%2**32)-2**31
    def typed(value,kind):
        return (type(value) is int and -(2**31)<=value<2**31) if kind=='i32' else type(value) is bool
    def execute(fid,argv,depth):
        if depth>64:raise Invalid('Çağrı derinliği aşıldı')
        f=funcs[fid]
        if len(argv)!=len(f['params']) or any(not typed(v,p['type']) for v,p in zip(argv,f['params'])):raise Invalid('Çağrı argümanı uyuşmuyor')
        blocks={b['id']:b for b in f['blocks']};bid=f['entry'];incoming=argv
        while True:
            tick();block=blocks[bid];scope={p['id']:v for p,v in zip(block['params'],incoming)}
            for op in block['ops']:
                tick();code=op['opcode'];values=[scope[x] for x in op.get('inputs',[])]
                if code=='const':result=op['value']
                elif code=='call':result=execute(op['callee'],values,depth+1)
                elif code=='eq':result=values[0]==values[1]
                elif code=='lt':result=values[0]<values[1]
                elif code=='add':result=wrap(values[0]+values[1])
                elif code=='sub':result=wrap(values[0]-values[1])
                elif code=='mul':result=wrap(values[0]*values[1])
                else:
                    a,b=values
                    if b==0:raise ArithmeticError('division by zero')
                    quotient=(abs(a)//abs(b))*(-1 if (a<0)!=(b<0) else 1)
                    result=wrap(quotient) if code=='div' else wrap(a-quotient*b)
                scope[op['id']]=result
            tick();term=block['term']
            if term['kind']=='return':return scope[term['value']]
            edge=term if term['kind']=='branch' else term['if_true' if scope[term['condition']] else 'if_false']
            bid=edge['target'];incoming=[scope[x] for x in edge['args']]
    return execute(function_id,args,0)
