"""Portable P/0.2 lowering helpers for bounded numeric formatting."""


def unsigned_i32_decimal(region, ident, number):
    """Format a nonnegative i32 known by the caller to be within P limits."""
    zero, ten, empty, zero_text = (ident() for _ in range(4))
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':ten,'type':{'kind':'i32'},'value':'10'},
                   {'op':'unicode','id':empty,'points':[]}, {'op':'unicode','id':zero_text,'points':[48]}])
    digits=[];numbers=[]
    for n in range(10):
        digit,value=ident(),ident();digits.append(digit);numbers.append(value)
        region.extend([{'op':'unicode','id':digit,'points':[48+n]}, {'op':'const','id':value,'type':{'kind':'i32'},'value':str(n)}])
    cursor,output,cursor_final,output_final,test,quotient,product,remainder,digit,next_output=(ident() for _ in range(10))
    entry=ident();blocks=[];current=entry
    for n in range(9):
        equal,yes,next_block=(ident() for _ in range(3))
        blocks.extend([{'id':current,'params':[],'body':[{'op':'eq','id':equal,'left':remainder,'right':numbers[n]}],
                        'term':{'kind':'branch','condition':equal,'trueTarget':yes,'trueArgs':[],'falseTarget':next_block,'falseArgs':[]}},
                       {'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':digits[n]}}]);current=next_block
    blocks.append({'id':current,'params':[],'body':[],'term':{'kind':'yield','value':digits[9]}});blocks.sort(key=lambda b:b['id'])
    region.append({'op':'loop','state':[{'id':cursor,'initial':number,'result':cursor_final},{'id':output,'initial':empty,'result':output_final}],
                   'condition':[{'op':'lt','id':test,'left':zero,'right':cursor}],'test':test,
                   'body':[{'op':'div','id':quotient,'left':cursor,'right':ten},{'op':'mul','id':product,'left':quotient,'right':ten},
                           {'op':'sub','id':remainder,'left':cursor,'right':product},
                           {'op':'cfg','id':digit,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks},
                           {'op':'unicodeConcat','id':next_output,'left':digit,'right':output}], 'next':[quotient,next_output]})
    is_zero,entry,yes,no,result=(ident() for _ in range(5));region.append({'op':'eq','id':is_zero,'left':number,'right':zero})
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_zero,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},
            {'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':zero_text}}, {'id':no,'params':[],'body':[],'term':{'kind':'yield','value':output_final}}]
    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks})
    return result


def signed_i64_decimal(region, ident, number):
    """Format every signed i64, retaining a negative cursor to handle MIN."""
    zero,ten,empty,zero_text,minus=(ident() for _ in range(5))
    region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'const','id':ten,'type':{'kind':'i64'},'value':'10'},
                   {'op':'unicode','id':empty,'points':[]},{'op':'unicode','id':zero_text,'points':[48]},{'op':'unicode','id':minus,'points':[45]}])
    digits=[];numbers=[]
    for n in range(10):
        digit,value=ident(),ident();digits.append(digit);numbers.append(value)
        region.extend([{'op':'unicode','id':digit,'points':[48+n]},{'op':'const','id':value,'type':{'kind':'i64'},'value':str(-n)}])
    positive,negative,entry,yes,no,initial=(ident() for _ in range(6))
    region.append({'op':'lt','id':positive,'left':zero,'right':number})
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':positive,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'sub','id':negative,'left':zero,'right':number}],'term':{'kind':'yield','value':negative}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':number}}]
    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':initial,'type':{'kind':'i64'},'entry':entry,'args':[],'blocks':blocks})
    cursor,output,cursor_final,output_final,test,quotient,product,remainder,digit,next_output=(ident() for _ in range(10))
    entry=ident();blocks=[];current=entry
    for n in range(9):
        equal,yes,next_block=(ident() for _ in range(3))
        blocks.extend([{'id':current,'params':[],'body':[{'op':'eq','id':equal,'left':remainder,'right':numbers[n]}],'term':{'kind':'branch','condition':equal,'trueTarget':yes,'trueArgs':[],'falseTarget':next_block,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':digits[n]}}]);current=next_block
    blocks.append({'id':current,'params':[],'body':[],'term':{'kind':'yield','value':digits[9]}});blocks.sort(key=lambda b:b['id'])
    region.append({'op':'loop','state':[{'id':cursor,'initial':initial,'result':cursor_final},{'id':output,'initial':empty,'result':output_final}],
                   'condition':[{'op':'lt','id':test,'left':cursor,'right':zero}],'test':test,
                   'body':[{'op':'div','id':quotient,'left':cursor,'right':ten},{'op':'mul','id':product,'left':quotient,'right':ten},{'op':'sub','id':remainder,'left':cursor,'right':product},{'op':'cfg','id':digit,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks},{'op':'unicodeConcat','id':next_output,'left':digit,'right':output}],'next':[quotient,next_output]})
    is_zero,entry,yes,no,magnitude=(ident() for _ in range(5));region.append({'op':'eq','id':is_zero,'left':number,'right':zero})
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_zero,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':zero_text}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':output_final}}];blocks.sort(key=lambda b:b['id'])
    region.append({'op':'cfg','id':magnitude,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks})
    is_negative,entry,yes,no,signed,result=(ident() for _ in range(6));region.append({'op':'lt','id':is_negative,'left':number,'right':zero})
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':is_negative,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'unicodeConcat','id':signed,'left':minus,'right':magnitude}],'term':{'kind':'yield','value':signed}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':magnitude}}];blocks.sort(key=lambda b:b['id'])
    region.append({'op':'cfg','id':result,'type':{'kind':'unicode','nullable':False},'entry':entry,'args':[],'blocks':blocks})
    return result


def floor_i64_divmod(region, ident, left, right, *, remainder=False):
    """Floor signed i64 division/modulo using wrapping P arithmetic."""
    zero,one,quotient,product,rest,rest_zero,left_negative,right_negative,same_sign,opposite=(ident() for _ in range(10))
    region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'}, {'op':'const','id':one,'type':{'kind':'i64'},'value':'1'},
                   {'op':'div','id':quotient,'left':left,'right':right},{'op':'mul','id':product,'left':quotient,'right':right},
                   {'op':'sub','id':rest,'left':left,'right':product},{'op':'eq','id':rest_zero,'left':rest,'right':zero},
                   {'op':'lt','id':left_negative,'left':left,'right':zero},{'op':'lt','id':right_negative,'left':right,'right':zero},
                   {'op':'eq','id':same_sign,'left':left_negative,'right':right_negative},{'op':'not','id':opposite,'value':same_sign}])
    entry,nonzero,plain,adjust,no_adjust,result=(ident() for _ in range(6));adjusted=ident()
    base=rest if remainder else quotient
    adjustment={'op':'add','id':adjusted,'left':rest,'right':right} if remainder else {'op':'sub','id':adjusted,'left':quotient,'right':one}
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':rest_zero,'trueTarget':plain,'trueArgs':[],'falseTarget':nonzero,'falseArgs':[]}},{'id':plain,'params':[],'body':[],'term':{'kind':'yield','value':base}},
            {'id':nonzero,'params':[],'body':[],'term':{'kind':'branch','condition':opposite,'trueTarget':adjust,'trueArgs':[],'falseTarget':no_adjust,'falseArgs':[]}},{'id':adjust,'params':[],'body':[adjustment],'term':{'kind':'yield','value':adjusted}},{'id':no_adjust,'params':[],'body':[],'term':{'kind':'yield','value':base}}]
    blocks.sort(key=lambda block:block['id']);region.append({'op':'cfg','id':result,'type':{'kind':'i64'},'entry':entry,'args':[],'blocks':blocks});return result


def signed_i64_text(region, ident, number):
    """Format a signed i64 as ASCII UTF-16 text."""
    temporary=[];result=signed_i64_decimal(temporary,ident,number);pending=[temporary]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('op')=='unicode': node['op']='text';node['units']=node.pop('points')
            elif node.get('op')=='unicodeConcat': node['op']='concat'
            if node.get('op')=='cfg' and node.get('type',{}).get('kind')=='unicode': node['type']={'kind':'text','nullable':False}
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    region.extend(temporary);return result


def signed_i64_bytes(region, ident, number):
    """Format a signed i64 as ASCII bytes."""
    temporary=[];result=signed_i64_decimal(temporary,ident,number);pending=[temporary]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            if node.get('op')=='unicode': node['op']='bytes';node['units']=node.pop('points')
            elif node.get('op')=='unicodeConcat': node['op']='bytesConcat'
            if node.get('op')=='cfg' and node.get('type',{}).get('kind')=='unicode': node['type']={'kind':'bytes'}
            pending.extend(node.values())
        elif isinstance(node,list): pending.extend(node)
    region.extend(temporary);return result


def trunc_bigint_divmod(region, ident, left, right, *, remainder=False, zero_error='javascript.RangeError'):
    """Truncate signed bigint division toward zero with source-specific zero error."""
    zero,one,is_zero,quotient,rem,ln,rn,same,opposite,rem_zero,nonzero=(ident() for _ in range(11))
    region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},
                   {'op':'eq','id':is_zero,'left':right,'right':zero},{'op':'if','condition':is_zero,'then':[{'op':'throw','type':zero_error}],'else':[]},
                   {'op':'floorDiv','id':quotient,'left':left,'right':right},{'op':'mod','id':rem,'left':left,'right':right},
                   {'op':'lt','id':ln,'left':left,'right':zero},{'op':'lt','id':rn,'left':right,'right':zero},{'op':'eq','id':same,'left':ln,'right':rn},{'op':'not','id':opposite,'value':same},
                   {'op':'eq','id':rem_zero,'left':rem,'right':zero},{'op':'not','id':nonzero,'value':rem_zero}])
    entry,check,adjust,plain,result,adjusted=(ident() for _ in range(6));base=rem if remainder else quotient
    operation={'op':'sub' if remainder else 'add','id':adjusted,'left':rem if remainder else quotient,'right':right if remainder else one}
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':opposite,'trueTarget':check,'trueArgs':[],'falseTarget':plain,'falseArgs':[]}},{'id':check,'params':[],'body':[],'term':{'kind':'branch','condition':nonzero,'trueTarget':adjust,'trueArgs':[],'falseTarget':plain,'falseArgs':[]}},{'id':adjust,'params':[],'body':[operation],'term':{'kind':'yield','value':adjusted}},{'id':plain,'params':[],'body':[],'term':{'kind':'yield','value':base}}]
    blocks.sort(key=lambda b:b['id']);region.append({'op':'cfg','id':result,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks});return result


def bigint_power(region, ident, base, exponent, *, negative_error):
    """Exponentiation by squaring with checked nonnegative bigint exponent."""
    zero,one,two,negative=(ident() for _ in range(4));region.extend([{'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},{'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},{'op':'lt','id':negative,'left':exponent,'right':zero},{'op':'if','condition':negative,'then':[{'op':'throw','type':negative_error}],'else':[]}])
    current,remaining,acc,current_end,remaining_end,result,test,rem,odd,next_remaining=(ident() for _ in range(10))
    body=[{'op':'mod','id':rem,'left':remaining,'right':two},{'op':'eq','id':odd,'left':rem,'right':one},{'op':'floorDiv','id':next_remaining,'left':remaining,'right':two}]
    entry,yes,no,next_acc,product=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':odd,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'mul','id':product,'left':acc,'right':current}],'term':{'kind':'yield','value':product}},{'id':no,'params':[],'body':[],'term':{'kind':'yield','value':acc}}];blocks.sort(key=lambda b:b['id']);body.append({'op':'cfg','id':next_acc,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks})
    done=ident();body.append({'op':'eq','id':done,'left':next_remaining,'right':zero});entry,yes,no,next_base,square=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':done,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[],'term':{'kind':'yield','value':current}},{'id':no,'params':[],'body':[{'op':'mul','id':square,'left':current,'right':current}],'term':{'kind':'yield','value':square}}];blocks.sort(key=lambda b:b['id']);body.append({'op':'cfg','id':next_base,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks})
    region.append({'op':'loop','state':[{'id':current,'initial':base,'result':current_end},{'id':remaining,'initial':exponent,'result':remaining_end},{'id':acc,'initial':one,'result':result}],'condition':[{'op':'lt','id':test,'left':zero,'right':remaining}],'test':test,'body':body,'next':[next_base,next_remaining,next_acc]});return result


def signed_i64_to_bigint(region, ident, value):
    """Convert i64 exactly using signed base-65536 digits."""
    zero,radix_i64,radix_big,initial,one=(ident() for _ in range(5));region.extend([{'op':'const','id':zero,'type':{'kind':'i64'},'value':'0'},{'op':'const','id':radix_i64,'type':{'kind':'i64'},'value':'65536'},{'op':'const','id':radix_big,'type':{'kind':'bigint'},'value':'65536'},{'op':'const','id':initial,'type':{'kind':'bigint'},'value':'0'},{'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'}])
    cursor,weight,acc,cursor_end,weight_end,result,eq,test,q,product,rem,narrow,digit,term,next_acc,next_weight=(ident() for _ in range(16))
    finished,entry,stop,more,doubled=(ident() for _ in range(5));blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':finished,'trueTarget':stop,'trueArgs':[],'falseTarget':more,'falseArgs':[]}},{'id':stop,'params':[],'body':[],'term':{'kind':'yield','value':weight}},{'id':more,'params':[],'body':[{'op':'mul','id':doubled,'left':weight,'right':radix_big}],'term':{'kind':'yield','value':doubled}}];blocks.sort(key=lambda block:block['id'])
    region.append({'op':'loop','state':[{'id':cursor,'initial':value,'result':cursor_end},{'id':weight,'initial':one,'result':weight_end},{'id':acc,'initial':initial,'result':result}],
        'condition':[{'op':'eq','id':eq,'left':cursor,'right':zero},{'op':'not','id':test,'value':eq}],'test':test,
        'body':[{'op':'div','id':q,'left':cursor,'right':radix_i64},{'op':'mul','id':product,'left':q,'right':radix_i64},{'op':'sub','id':rem,'left':cursor,'right':product},{'op':'i64ToI32','id':narrow,'value':rem},{'op':'i32ToBigint','id':digit,'value':narrow},{'op':'mul','id':term,'left':digit,'right':weight},{'op':'add','id':next_acc,'left':acc,'right':term},{'op':'eq','id':finished,'left':q,'right':zero},{'op':'cfg','id':next_weight,'type':{'kind':'bigint'},'entry':entry,'args':[],'blocks':blocks}],
        'next':[q,next_weight,next_acc]});return result


def bigint_to_signed_width(region, ident, value, kind):
    """Convert bigint's low 32/64 bits to a signed P integer."""
    if kind not in ('i32','i64'): fail('INVALID_PROGRAM','signed conversion kind')
    width=32 if kind=='i32' else 64;modulus,radix=(ident() for _ in range(2));region.extend([{'op':'const','id':modulus,'type':{'kind':'bigint'},'value':str(1<<width)},{'op':'const','id':radix,'type':{'kind':'bigint'},'value':'65536'}]);cursor=ident();region.append({'op':'mod','id':cursor,'left':value,'right':modulus});digits=[]
    for _ in range(width//16):
        digit,narrow,next_cursor=(ident() for _ in range(3));region.extend([{'op':'mod','id':digit,'left':cursor,'right':radix},{'op':'bigintToIndex','id':narrow,'value':digit},{'op':'floorDiv','id':next_cursor,'left':cursor,'right':radix}]);digits.append(narrow);cursor=next_cursor
    zero,base=ident(),ident();region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},{'op':'const','id':base,'type':{'kind':kind},'value':'65536'}]);acc=zero
    for digit in reversed(digits):
        limb=digit
        if kind=='i64': limb=ident();region.append({'op':'i32ToI64','id':limb,'value':digit})
        product,out=ident(),ident();region.extend([{'op':'mul','id':product,'left':acc,'right':base},{'op':'add','id':out,'left':product,'right':limb}]);acc=out
    return acc
