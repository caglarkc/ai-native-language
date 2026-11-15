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
