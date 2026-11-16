"""Lower signed fixed-width bit operations to portable P scalar control flow."""
from .codec import fail


def bit_not(region, ident, value, kind):
    if kind not in ('i32', 'i64', 'bigint'): fail('UNSUPPORTED_FEATURE', 'bitwise complement type')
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


def bigint_bit_binary(region, ident, left, right, operator):
    """Bitwise operations on unbounded signed two's-complement integers."""
    if operator not in ('and','or','xor'): fail('INVALID_PROGRAM','bigint bitwise operator')
    def choose(body, condition, yes, no, typ):
        entry,a,b,out=(ident() for _ in range(4))
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':a,'trueArgs':[],'falseTarget':b,'falseArgs':[]}},{'id':a,'params':[],'body':[],'term':{'kind':'yield','value':yes}},{'id':b,'params':[],'body':[],'term':{'kind':'yield','value':no}}]
        blocks.sort(key=lambda block:block['id']);body.append({'op':'cfg','id':out,'type':{'kind':typ},'entry':entry,'args':[],'blocks':blocks});return out
    def xor(body,a,b):
        same,out=ident(),ident();body.extend([{'op':'eq','id':same,'left':a,'right':b},{'op':'not','id':out,'value':same}]);return out
    def combine(body,a,b):
        if operator=='and': return choose(body,a,b,false,'bool')
        if operator=='or': return choose(body,a,true,b,'bool')
        return xor(body,a,b)
    zero,one,two,true,false=(ident() for _ in range(5));region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},{'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},{'op':'const','id':true,'type':{'kind':'bool'},'value':True},{'op':'const','id':false,'type':{'kind':'bool'},'value':False}])
    sa,sb=ident(),ident();region.extend([{'op':'lt','id':sa,'left':left,'right':zero},{'op':'lt','id':sb,'left':right,'right':zero}])
    # Calculate complements only on negative operands to avoid a spurious
    # resource-limit error for a positive value at the configured digit limit.
    def magnitude(value,sign):
        entry,yes,no,out,complement=(ident() for _ in range(5))
        minus=ident();region.append({'op':'const','id':minus,'type':{'kind':'bigint'},'value':'-1'})
        blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':sign,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'sub','id':complement,'left':minus,'right':value}],'term':{'kind':'yield','value':complement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':value}}]
        blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks});return out
    left_mag=magnitude(left,sa);right_mag=magnitude(right,sb);result_sign=combine(region,sa,sb)
    a,b,weight,acc,aend,bend,wend,result,test,az,bz=(ident() for _ in range(11))
    condition=[{'op':'eq','id':az,'left':a,'right':zero},{'op':'eq','id':bz,'left':b,'right':zero}]
    both=choose(condition,az,bz,false,'bool');condition.append({'op':'not','id':test,'value':both})
    rem_a,rem_b,next_a,next_b,za,zb,ba,bb=(ident() for _ in range(8));body=[{'op':'mod','id':rem_a,'left':a,'right':two},{'op':'mod','id':rem_b,'left':b,'right':two},{'op':'floorDiv','id':next_a,'left':a,'right':two},{'op':'floorDiv','id':next_b,'left':b,'right':two},{'op':'eq','id':za,'left':rem_a,'right':zero},{'op':'eq','id':zb,'left':rem_b,'right':zero},{'op':'not','id':ba,'value':za},{'op':'not','id':bb,'value':zb}]
    original_a=xor(body,ba,sa);original_b=xor(body,bb,sb);bit=combine(body,original_a,original_b);stored_bit=xor(body,bit,result_sign)
    increment=choose(body,stored_bit,weight,zero,'bigint');next_acc=ident();body.append({'op':'add','id':next_acc,'left':acc,'right':increment})
    next_az,next_bz=ident(),ident();body.extend([{'op':'eq','id':next_az,'left':next_a,'right':zero},{'op':'eq','id':next_bz,'left':next_b,'right':zero}]);done=choose(body,next_az,next_bz,false,'bool')
    entry,stop,more,next_weight,doubled=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':done,'trueTarget':stop,'trueArgs':[],'falseTarget':more,'falseArgs':[]}},{'id':stop,'params':[],'body':[],'term':{'kind':'yield','value':weight}},{'id':more,'params':[],'body':[{'op':'mul','id':doubled,'left':weight,'right':two}],'term':{'kind':'yield','value':doubled}}];blocks.sort(key=lambda block:block['id']);body.append({'op':'cfg','id':next_weight,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks})
    region.append({'op':'loop','state':[{'id':a,'initial':left_mag,'result':aend},{'id':b,'initial':right_mag,'result':bend},{'id':weight,'initial':one,'result':wend},{'id':acc,'initial':zero,'result':result}],'condition':condition,'test':test,'body':body,'next':[next_a,next_b,next_weight,next_acc]})
    entry,yes,no,out,complement,minus=(ident() for _ in range(6));region.append({'op':'const','id':minus,'type':{'kind':'bigint'},'value':'-1'});blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':result_sign,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'sub','id':complement,'left':minus,'right':result}],'term':{'kind':'yield','value':complement}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':result}}];blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':out,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks});return out


def checked_shift_count(region, ident, value, kind, width, exception_type):
    """Validate a signed count and saturate it at the operand width."""
    if kind not in ('i32','i64') or width not in (8,16,32,64) or not isinstance(exception_type,str) or not exception_type: fail('INVALID_PROGRAM','shift count contract')
    zero,limit,negative,below,cap=(ident() for _ in range(5))
    region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'const','id':limit,'type':{'kind':kind},'value':str(width)},{'op':'lt','id':negative,'left':value,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':exception_type}],'else':[]},{'op':'lt','id':below,'left':value,'right':limit},{'op':'const','id':cap,'type':{'kind':'i32'},'value':str(width)}])
    entry,yes,no,out=(ident() for _ in range(4));yes_body=[];actual=value
    if kind=='i64': actual=ident();yes_body.append({'op':'i64ToI32','id':actual,'value':value})
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':below,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':yes_body,'term':{'kind':'yield','value':actual}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':cap}}]
    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return out


def bigint_shift_dynamic(region, ident, value, count, mode, *, reverse_negative):
    """Dynamic signed-count bigint shift; caller checks negatives when needed."""
    if mode not in ('left','right') or type(reverse_negative) is not bool: fail('INVALID_PROGRAM','bigint shift mode')
    def choose(body,condition,yes,no,typ):
        entry,a,b,out=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':condition,'trueTarget':a,'trueArgs':[],'falseTarget':b,'falseArgs':[]}},{'id':a,'params':[],'body':[],'term':{'kind':'yield','value':yes}},{'id':b,'params':[],'body':[],'term':{'kind':'yield','value':no}}];blocks.sort(key=lambda x:x['id']);body.append({'op':'cfg','id':out,'type':{'kind':typ},'entry':entry,'args':[],'blocks':blocks});return out
    zero,one,two,minus,negative,neg_count=(ident() for _ in range(6));region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},{'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},{'op':'const','id':minus,'type':{'kind':'bigint'},'value':'-1'},{'op':'lt','id':negative,'left':count,'right':zero},{'op':'sub','id':neg_count,'left':zero,'right':count}])
    remaining0=choose(region,negative,neg_count,count,'bigint') if reverse_negative else count
    is_left=ident();region.append({'op':'not','id':is_left,'value':negative}) if mode=='left' and reverse_negative else None
    if mode=='right' and reverse_negative: is_left=negative
    elif not reverse_negative: region.append({'op':'const','id':is_left,'type':{'kind':'bool'},'value':mode=='left'})
    current,remaining,result,remaining_result,is_zero,is_minus,right_done,done,count_positive,test=(ident() for _ in range(10))
    condition=[{'op':'eq','id':is_zero,'left':current,'right':zero},{'op':'eq','id':is_minus,'left':current,'right':minus}]
    right_done=choose(condition,is_zero,is_zero,is_minus,'bool');done=choose(condition,is_left,is_zero,right_done,'bool')
    condition.extend([{'op':'lt','id':count_positive,'left':zero,'right':remaining},{'op':'not','id':test,'value':done}]);active=choose(condition,count_positive,test,count_positive,'bool')
    entry,left_block,right_block,next_value,doubled,halved,next_count=(ident() for _ in range(7));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_left,'trueTarget':left_block,'trueArgs':[],'falseTarget':right_block,'falseArgs':[]}},{'id':left_block,'params':[],'body':[{'op':'mul','id':doubled,'left':current,'right':two}],'term':{'kind':'yield','value':doubled}},{'id':right_block,'params':[],'body':[{'op':'floorDiv','id':halved,'left':current,'right':two}],'term':{'kind':'yield','value':halved}}];blocks.sort(key=lambda x:x['id'])
    body=[{'op':'cfg','id':next_value,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks},{'op':'sub','id':next_count,'left':remaining,'right':one}]
    region.append({'op':'loop','state':[{'id':current,'initial':value,'result':result},{'id':remaining,'initial':remaining0,'result':remaining_result}],'condition':condition,'test':active,'body':body,'next':[next_value,next_count]});return result


def unsigned_i32_f64(region, ident, value):
    """Convert the i32 bit pattern to its exact unsigned binary64 value."""
    zero,one,two,minimum,negative,adjusted=(ident() for _ in range(6));region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},{'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},{'op':'const','id':two,'type':{'kind':'i32'},'value':'2'},{'op':'const','id':minimum,'type':{'kind':'i32'},'value':'-2147483648'},{'op':'lt','id':negative,'left':value,'right':zero},{'op':'sub','id':adjusted,'left':value,'right':minimum}])
    def choose(body,cond,yes,no,kind):
        entry,a,b,out=(ident() for _ in range(4));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':cond,'trueTarget':a,'trueArgs':[],'falseTarget':b,'falseArgs':[]}},{'id':a,'params':[],'body':[],'term':{'kind':'yield','value':yes}},{'id':b,'params':[],'body':[],'term':{'kind':'yield','value':no}}];blocks.sort(key=lambda x:x['id']);body.append({'op':'cfg','id':out,'type':{'kind':kind},'entry':entry,'args':[],'blocks':blocks});return out
    low=choose(region,negative,adjusted,value,'i32');fzero,fone,fhigh=(ident() for _ in range(3));region.extend([{'op':'f64','id':fzero,'bits':'0000000000000000'},{'op':'f64','id':fone,'bits':'3ff0000000000000'},{'op':'f64','id':fhigh,'bits':'41e0000000000000'}]);initial=choose(region,negative,fhigh,fzero,'f64')
    cursor,weight,acc,cursor_end,weight_end,result,test,quotient,product,rem,has_bit,increment,next_acc,next_weight=(ident() for _ in range(14))
    condition=[{'op':'lt','id':test,'left':zero,'right':cursor}];body=[{'op':'div','id':quotient,'left':cursor,'right':two},{'op':'mul','id':product,'left':quotient,'right':two},{'op':'sub','id':rem,'left':cursor,'right':product},{'op':'eq','id':has_bit,'left':rem,'right':one}]
    increment=choose(body,has_bit,weight,fzero,'f64');body.extend([{'op':'f64Add','id':next_acc,'left':acc,'right':increment},{'op':'f64Add','id':next_weight,'left':weight,'right':weight}])
    region.append({'op':'loop','state':[{'id':cursor,'initial':low,'result':cursor_end},{'id':weight,'initial':fone,'result':weight_end},{'id':acc,'initial':initial,'result':result}],'condition':condition,'test':test,'body':body,'next':[quotient,next_weight,next_acc]});return result


def unsigned_shift_count(region, ident, value, width):
    """Clamp a validated nonnegative bigint count to a fixed width."""
    if width not in (8,16,32,64): fail('INVALID_PROGRAM','unsigned shift width')
    limit,below,cap=(ident() for _ in range(3));region.extend([{'op':'const','id':limit,'type':{'kind':'bigint'},'value':str(width)},{'op':'lt','id':below,'left':value,'right':limit},{'op':'const','id':cap,'type':{'kind':'i32'},'value':str(width)}])
    entry,yes,no,actual,out=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':below,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'bigintToIndex','id':actual,'value':value}],'term':{'kind':'yield','value':actual}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':cap}}];blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':out,'type':{'kind':'i32'},'entry':entry,'args':[],'blocks':blocks});return out
