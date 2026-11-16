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


def masked_shift_count(region, ident, value, width):
    """Low five/six bits of an i32 Java/JavaScript shift count."""
    if width not in (32,64): fail('INVALID_PROGRAM','shift width')
    zero,modulus,q,product,rest,negative,adjusted=(ident() for _ in range(7))
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':modulus,'type':{'kind':'i32'},'value':str(width)},
                   {'op':'div','id':q,'left':value,'right':modulus},
                   {'op':'mul','id':product,'left':q,'right':modulus},
                   {'op':'sub','id':rest,'left':value,'right':product},
                   {'op':'lt','id':negative,'left':rest,'right':zero},
                   {'op':'add','id':adjusted,'left':rest,'right':modulus}])
    entry,yes,no,result=(ident() for _ in range(4))
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':negative,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':adjusted}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':rest}}]
    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return result


def bit_shift(region, ident, value, count, kind, mode):
    """Shift by a nonnegative bounded i32 count; signed right is arithmetic."""
    if kind not in ('i32','i64') or mode not in ('left','right','unsignedRight'): fail('UNSUPPORTED_FEATURE','fixed-width shift')
    width=32 if kind=='i32' else 64
    zero,one,two,minimum,zero_count,one_count=(ident() for _ in range(6))
    region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'const','id':one,'type':{'kind':kind},'value':'1'},{'op':'const','id':two,'type':{'kind':kind},'value':'2'},{'op':'const','id':minimum,'type':{'kind':kind},'value':str(-(1<<(width-1)))},{'op':'const','id':zero_count,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one_count,'type':{'kind':'i32'},'value':'1'}])
    cursor,remaining,result,remaining_result,test,next_remaining=(ident() for _ in range(6));body=[]
    if mode=='left':
        next_value=ident();body.append({'op':'add','id':next_value,'left':cursor,'right':cursor})
    else:
        quotient,product,rest,negative,nonzero,odd,adjusted=(ident() for _ in range(7))
        body.extend([{'op':'div','id':quotient,'left':cursor,'right':two},{'op':'mul','id':product,'left':quotient,'right':two},{'op':'sub','id':rest,'left':cursor,'right':product},{'op':'lt','id':negative,'left':cursor,'right':zero},{'op':'eq','id':nonzero,'left':rest,'right':zero},{'op':'not','id':odd,'value':nonzero},{'op':'sub','id':adjusted,'left':quotient,'right':one}])
        entry,neg,rounded,plain,signed=(ident() for _ in range(5))
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':negative,'trueTarget':neg,'trueArgs':[],'falseTarget':plain,'falseArgs':[]}},{'id':neg,'params':[],'body':[],'term':{'kind':'branch','condition':odd,'trueTarget':rounded,'trueArgs':[],'falseTarget':plain,'falseArgs':[]}},{'id':rounded,'params':[],'body':[],'term':{'kind':'yield','value':adjusted}},{'id':plain,'params':[],'body':[],'term':{'kind':'yield','value':quotient}}]
        blocks.sort(key=lambda b:b['id']);body.append({'op':'cfg','id':signed,'type':{'kind':kind},'entry':entry,'args':[],'blocks':blocks});next_value=signed
        if mode=='unsignedRight':
            unsigned=ident();body.append({'op':'sub','id':unsigned,'left':signed,'right':minimum})
            entry,yes,no,next_value=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':negative,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':unsigned}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':signed}}];blocks.sort(key=lambda b:b['id']);body.append({'op':'cfg','id':next_value,'type':{'kind':kind},'entry':entry,'args':[],'blocks':blocks})
    body.append({'op':'sub','id':next_remaining,'left':remaining,'right':one_count})
    region.append({'op':'loop','state':[{'id':cursor,'initial':value,'result':result},{'id':remaining,'initial':count,'result':remaining_result}],'condition':[{'op':'lt','id':test,'left':zero_count,'right':remaining}],'test':test,'body':body,'next':[next_value,next_remaining]});return result


def bigint_shift_constant(region, ident, value, count, mode):
    """Shift an arbitrary-precision value by a bounded nonnegative constant."""
    if type(count) is not int or not 0<=count<=256 or mode not in ('left','right'): fail('UNSUPPORTED_FEATURE','bigint shift count')
    zero,one,two,initial=(ident() for _ in range(4))
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},{'op':'const','id':initial,'type':{'kind':'i32'},'value':str(count)}])
    cursor,remaining,result,end,test,next_value,next_remaining=(ident() for _ in range(7))
    region.append({'op':'loop','state':[{'id':cursor,'initial':value,'result':result},{'id':remaining,'initial':initial,'result':end}],
                   'condition':[{'op':'lt','id':test,'left':zero,'right':remaining}],'test':test,
                   'body':[{'op':'mul' if mode=='left' else 'floorDiv','id':next_value,'left':cursor,'right':two},{'op':'sub','id':next_remaining,'left':remaining,'right':one}],
                   'next':[next_value,next_remaining]});return result
