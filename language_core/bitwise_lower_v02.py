"""Lower signed fixed-width bit operations to portable P scalar control flow."""
from .codec import fail


def bit_not(region, ident, value, kind):
    if kind not in ('i32', 'i64'): fail('UNSUPPORTED_FEATURE', 'fixed-width bitwise type')
    minus=ident(); result=ident()
    region.extend([{'op':'const','id':minus,'type':{'kind':kind},'value':'-1'},
                   {'op':'sub','id':result,'left':minus,'right':value}])
    return result


def bit_binary(region, ident, left, right, kind, operator):
    if kind not in ('i32','i64') or operator not in ('and','or','xor'):
        fail('UNSUPPORTED_FEATURE','fixed-width bitwise operation')
    bits=32 if kind=='i32' else 64
    def const(value):
        result=ident();region.append({'op':'const','id':result,'type':{'kind':kind},'value':str(value)});return result
    def select(body, condition, yes, no, typ=kind):
        entry=ident();a=ident();b=ident();out=ident()
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':a,'trueArgs':[],'falseTarget':b,'falseArgs':[]}},
                {'id':a,'params':[],'body':[],'term':{'kind':'yield','value':yes}},
                {'id':b,'params':[],'body':[],'term':{'kind':'yield','value':no}}]
        blocks.sort(key=lambda block:block['id']);body.append({'op':'cfg','id':out,'type':{'kind':typ},'entry':entry,'args':[],'blocks':blocks});return out
    def combine(body,a,b):
        if operator=='and': return select(body,a,b,false,'bool')
        if operator=='or': return select(body,a,true,b,'bool')
        same=ident();out=ident();body.extend([{'op':'eq','id':same,'left':a,'right':b},{'op':'not','id':out,'value':same}]);return out
    zero=const(0);minimum=const(-(1 << (bits-1)));mask=const(1 << (bits-2));two=const(2)
    true=ident();false=ident();region.extend([{'op':'const','id':true,'type':{'kind':'bool'},'value':True},{'op':'const','id':false,'type':{'kind':'bool'},'value':False}])
    sign_a=ident();sign_b=ident();region.extend([{'op':'lt','id':sign_a,'left':left,'right':zero},{'op':'lt','id':sign_b,'left':right,'right':zero}])
    adjusted_a=ident();adjusted_b=ident();region.extend([{'op':'sub','id':adjusted_a,'left':left,'right':minimum},{'op':'sub','id':adjusted_b,'left':right,'right':minimum}])
    a0=select(region,sign_a,adjusted_a,left);b0=select(region,sign_b,adjusted_b,right)
    sign=combine(region,sign_a,sign_b);result0=select(region,sign,minimum,zero)
    a=ident();b=ident();m=ident();acc=ident();aend=ident();bend=ident();mend=ident();result=ident();test=ident()
    body=[];lt_a=ident();lt_b=ident();bit_a=ident();bit_b=ident();minus_a=ident();minus_b=ident()
    body.extend([{'op':'lt','id':lt_a,'left':a,'right':m},{'op':'lt','id':lt_b,'left':b,'right':m},
                 {'op':'not','id':bit_a,'value':lt_a},{'op':'not','id':bit_b,'value':lt_b},
                 {'op':'sub','id':minus_a,'left':a,'right':m},{'op':'sub','id':minus_b,'left':b,'right':m}])
    next_a=select(body,bit_a,minus_a,a);next_b=select(body,bit_b,minus_b,b);bit=combine(body,bit_a,bit_b)
    increment=select(body,bit,m,zero);next_acc=ident();next_m=ident()
    body.extend([{'op':'add','id':next_acc,'left':acc,'right':increment},{'op':'div','id':next_m,'left':m,'right':two}])
    region.append({'op':'loop','state':[{'id':a,'initial':a0,'result':aend},{'id':b,'initial':b0,'result':bend},{'id':m,'initial':mask,'result':mend},{'id':acc,'initial':result0,'result':result}],
                   'condition':[{'op':'lt','id':test,'left':zero,'right':m}],'test':test,'body':body,'next':[next_a,next_b,next_m,next_acc]})
    return result
