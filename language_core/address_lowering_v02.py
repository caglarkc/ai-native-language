"""Reusable bounded-array address representation lowered to ordinary P/0.2.

This is a compiler building block, not a native P pointer ABI.  Clients must
create one lifetime token per allocation, invalidate it on *every* exit, and
must not forge the generated private objects or resize backing arrays.  A
future primitive can replace this representation without exposing it to users.
"""
from .codec import fail


def array_address_support(ident, element):
    """Return private classes, helper functions, and their IDs for a scalar array.

    All addresses carry base identity, an offset, a captured length and a shared
    lifetime token.  Offset range is inclusive of one-past; access is not.
    """
    if element not in ('bool','i32','i64'):
        fail('UNSUPPORTED_FEATURE','address element type')
    token=ident(); address=ident(); ids={name:ident() for name in ('new','advance','load','store','difference','equal','less','invalidate')}
    ref=lambda c:{'kind':'ref','nominal':c,'nullable':False}
    nullable_ref=lambda c:{'kind':'ref','nominal':c,'nullable':True}
    scalar={'kind':element}; wide={'kind':'i64'};boolean={'kind':'bool'};array={'kind':'array','element':scalar,'nullable':False};unit={'kind':'unit'}
    classes=[{'id':token,'fields':[{'name':'live','type':boolean}]}, {'id':address,'fields':[{'name':'base','type':array},{'name':'length','type':wide},{'name':'offset','type':wide},{'name':'token','type':ref(token)}]}]
    functions=[]
    def make(name,types,returns,build):
        params=[{'id':ident(),'type':t} for t in types];body=[];build(body,*[p['id'] for p in params]);functions.append({'op':'function','id':ids[name],'params':params,'returns':returns,'body':body})
    def op(body,kind,**args):
        out=ident();body.append({'op':kind,'id':out,**args});return out
    def const(body,t,value): return op(body,'const',type=t,value=value)
    def guard(body,test,error='c.UndefinedBehavior'): body.append({'op':'if','condition':test,'then':[{'op':'throw','type':error}],'else':[]})
    def live(body,t):
        value=op(body,'load',object=t,field='live');guard(body,op(body,'not',value=value))
    def fields(body,p):
        null=const(body,nullable_ref(address),None);guard(body,op(body,'eq',left=p,right=null))
        base=op(body,'load',object=p,field='base');length=op(body,'load',object=p,field='length');offset=op(body,'load',object=p,field='offset');t=op(body,'load',object=p,field='token');live(body,t)
        actual=op(body,'arrayLength',array=base);actual=op(body,'i32ToI64',value=actual);same=op(body,'eq',left=length,right=actual);guard(body,op(body,'not',value=same),'c.InvalidAddressBacking')
        return base,length,offset,t
    def bounds(body,pos,length,*,deref=False):
        zero=const(body,wide,'0');guard(body,op(body,'lt',left=pos,right=zero))
        if deref:
            inside=op(body,'lt',left=pos,right=length);guard(body,op(body,'not',value=inside))
        else: guard(body,op(body,'lt',left=length,right=pos))
    def new(body,base,t,pos):
        live(body,t);length=op(body,'arrayLength',array=base);length=op(body,'i32ToI64',value=length);bounds(body,pos,length)
        result=op(body,'alloc',**{'class':address,'fields':{'base':base,'length':length,'offset':pos,'token':t}});body.append({'op':'return','value':result})
    def advance(body,p,delta):
        base,length,pos,t=fields(body,p);bounds(body,pos,length)
        zero=const(body,wide,'0');lowest=op(body,'sub',left=zero,right=pos);highest=op(body,'sub',left=length,right=pos)
        guard(body,op(body,'lt',left=delta,right=lowest));guard(body,op(body,'lt',left=highest,right=delta))
        newpos=op(body,'add',left=pos,right=delta);result=op(body,'alloc',**{'class':address,'fields':{'base':base,'length':length,'offset':newpos,'token':t}});body.append({'op':'return','value':result})
    def load(body,p):
        base,length,pos,_=fields(body,p);bounds(body,pos,length,deref=True);index=op(body,'i64ToI32',value=pos);value=op(body,'arrayLoad',array=base,index=index);body.append({'op':'return','value':value})
    def store(body,p,value):
        base,length,pos,_=fields(body,p);bounds(body,pos,length,deref=True);index=op(body,'i64ToI32',value=pos);body.extend([{'op':'arrayStore','array':base,'index':index,'value':value},{'op':'returnUnit'}])
    def compare(body,a,b,operator):
        base_a,len_a,pos_a,token_a=fields(body,a);base_b,len_b,pos_b,token_b=fields(body,b);bounds(body,pos_a,len_a);bounds(body,pos_b,len_b)
        for x,y in ((base_a,base_b),(token_a,token_b)):
            same=op(body,'eq',left=x,right=y);guard(body,op(body,'not',value=same),'c.UnsupportedPointerComparison')
        result=op(body,operator,left=pos_a,right=pos_b);body.append({'op':'return','value':result})
    def equal(body,a,b):
        null=const(body,nullable_ref(address),None);a_null=op(body,'eq',left=a,right=null);b_null=op(body,'eq',left=b,right=null)
        nonnull=[];compare(nonnull,a,b,'eq');false_body=[];false=const(false_body,boolean,False);false_body.append({'op':'return','value':false})
        body.append({'op':'if','condition':a_null,'then':[{'op':'return','value':b_null}],'else':[{'op':'if','condition':b_null,'then':false_body,'else':nonnull}]})
    def invalidate(body,t):
        false=const(body,boolean,False);body.extend([{'op':'store','object':t,'field':'live','value':false},{'op':'returnUnit'}])
    make('new',[array,ref(token),wide],ref(address),new)
    make('advance',[nullable_ref(address),wide],ref(address),advance)
    make('load',[nullable_ref(address)],scalar,load)
    make('store',[nullable_ref(address),scalar],unit,store)
    make('equal',[nullable_ref(address),nullable_ref(address)],boolean,equal)
    for name,operator,result in (('difference','sub',wide),('less','lt',boolean)):
        make(name,[nullable_ref(address),nullable_ref(address)],result,lambda body,a,b,operator=operator:compare(body,a,b,operator))
    make('invalidate',[ref(token)],unit,invalidate)
    return {'classes':sorted(classes,key=lambda c:c['id']),'functions':functions,'token':token,'address':address,'ids':ids}
