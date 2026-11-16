"""Portable integer-to-binary64 lowering using exact 32-bit components."""
from .bitwise_lower_v02 import bit_shift


def i64_to_f64(region, ident, value):
    """Round a signed i64 once, using the current binary64 addition mode.

    High and low halves are converted exactly.  The low half is signed, so a
    negative low half requires incrementing the high half before scaling.
    """
    count, low, zero, negative = (ident() for _ in range(4))
    region.extend([
        {'op': 'const', 'id': count, 'type': {'kind': 'i32'}, 'value': '32'},
        {'op': 'i64ToI32', 'id': low, 'value': value},
        {'op': 'const', 'id': zero, 'type': {'kind': 'i32'}, 'value': '0'},
        {'op': 'lt', 'id': negative, 'left': low, 'right': zero},
    ])
    high64 = bit_shift(region, ident, value, count, 'i64', 'right')
    high, low_float, high_float = (ident() for _ in range(3))
    region.extend([
        {'op': 'i64ToI32', 'id': high, 'value': high64},
        {'op': 'i32ToF64', 'id': low_float, 'value': low},
        {'op': 'i32ToF64', 'id': high_float, 'value': high},
    ])
    entry, yes, no, one, corrected, selected = (ident() for _ in range(6))
    blocks = [
        {'id': entry, 'params': [], 'body': [], 'term': {'kind': 'branch', 'condition': negative, 'trueTarget': yes, 'trueArgs': [], 'falseTarget': no, 'falseArgs': []}},
        {'id': yes, 'params': [], 'body': [{'op': 'f64', 'id': one, 'bits': '3ff0000000000000'}, {'op': 'f64Add', 'id': corrected, 'left': high_float, 'right': one}], 'term': {'kind': 'yield', 'value': corrected}},
        {'id': no, 'params': [], 'body': [], 'term': {'kind': 'yield', 'value': high_float}},
    ]
    blocks.sort(key=lambda block: block['id'])
    region.append({'op': 'cfg', 'id': selected, 'type': {'kind': 'f64'}, 'entry': entry, 'args': [], 'blocks': blocks})
    scale, scaled, result = (ident() for _ in range(3))
    region.extend([
        {'op': 'f64', 'id': scale, 'bits': '41f0000000000000'},
        {'op': 'f64Mul', 'id': scaled, 'left': selected, 'right': scale},
        {'op': 'f64Add', 'id': result, 'left': scaled, 'right': low_float},
    ])
    return result


def _choose(region, ident, condition, yes_value, no_value, kind, yes_body=None, no_body=None):
    entry, yes, no, result = (ident() for _ in range(4))
    blocks = [
        {'id': entry, 'params': [], 'body': [], 'term': {'kind': 'branch', 'condition': condition, 'trueTarget': yes, 'trueArgs': [], 'falseTarget': no, 'falseArgs': []}},
        {'id': yes, 'params': [], 'body': yes_body or [], 'term': {'kind': 'yield', 'value': yes_value}},
        {'id': no, 'params': [], 'body': no_body or [], 'term': {'kind': 'yield', 'value': no_value}},
    ]
    blocks.sort(key=lambda block: block['id'])
    region.append({'op': 'cfg', 'id': result, 'type': {'kind': kind}, 'entry': entry, 'args': [], 'blocks': blocks})
    return result


def unsigned_u64_to_f64(region, ident, value):
    """Convert a proven 0 <= bigint < 2**64 to binary64."""
    base, bias, high, low = (ident() for _ in range(4))
    region.extend([
        {'op': 'const', 'id': base, 'type': {'kind': 'bigint'}, 'value': '4294967296'},
        {'op': 'const', 'id': bias, 'type': {'kind': 'bigint'}, 'value': '2147483648'},
        {'op': 'floorDiv', 'id': high, 'left': value, 'right': base},
        {'op': 'mod', 'id': low, 'left': value, 'right': base},
    ])
    floats = []
    for part in (high, low):
        shifted, narrow, converted, f_bias, result = (ident() for _ in range(5))
        region.extend([
            {'op': 'sub', 'id': shifted, 'left': part, 'right': bias},
            {'op': 'bigintToIndex', 'id': narrow, 'value': shifted},
            {'op': 'i32ToF64', 'id': converted, 'value': narrow},
            {'op': 'f64', 'id': f_bias, 'bits': '41e0000000000000'},
            {'op': 'f64Add', 'id': result, 'left': converted, 'right': f_bias},
        ])
        floats.append(result)
    scale, product, result = (ident() for _ in range(3))
    region.extend([
        {'op': 'f64', 'id': scale, 'bits': '41f0000000000000'},
        {'op': 'f64Mul', 'id': product, 'left': floats[0], 'right': scale},
        {'op': 'f64Add', 'id': result, 'left': product, 'right': floats[1]},
    ])
    return result


def bigint_to_f64(region, ident, value, *, overflow_body=None, precision=53):
    """Round bigint to a binary significand and return its exact f64 value."""
    if precision not in (24,53): raise ValueError("significand precision")
    zero, one, two, threshold, izero, ione, false, true, negative = (ident() for _ in range(9))
    region.extend([
        {'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},
        {'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},
        {'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},
        {'op':'const','id':threshold,'type':{'kind':'bigint'},'value':str(1 << precision)},
        {'op':'const','id':izero,'type':{'kind':'i32'},'value':'0'},
        {'op':'const','id':ione,'type':{'kind':'i32'},'value':'1'},
        {'op':'const','id':false,'type':{'kind':'bool'},'value':False},
        {'op':'const','id':true,'type':{'kind':'bool'},'value':True},
        {'op':'lt','id':negative,'left':value,'right':zero},
    ])
    negated=ident();magnitude=_choose(region,ident,negative,negated,value,'bigint',[{'op':'sub','id':negated,'left':zero,'right':value}])
    cursor, count, last, sticky, end, exponent, final_last, final_sticky = (ident() for _ in range(8))
    small, test, quotient, remainder, bit, next_sticky, next_count = (ident() for _ in range(7))
    condition=[{'op':'lt','id':small,'left':cursor,'right':threshold},{'op':'not','id':test,'value':small}]
    body=[{'op':'floorDiv','id':quotient,'left':cursor,'right':two},{'op':'mod','id':remainder,'left':cursor,'right':two},{'op':'eq','id':bit,'left':remainder,'right':one}]
    next_sticky=_choose(body,ident,sticky,true,last,'bool')
    body.append({'op':'add','id':next_count,'left':count,'right':ione})
    region.append({'op':'loop','state':[{'id':cursor,'initial':magnitude,'result':end},{'id':count,'initial':izero,'result':exponent},{'id':last,'initial':false,'result':final_last},{'id':sticky,'initial':false,'result':final_sticky}],'condition':condition,'test':test,'body':body,'next':[quotient,next_count,bit,next_sticky]})
    parity, odd = ident(), ident()
    region.extend([{'op':'mod','id':parity,'left':end,'right':two},{'op':'eq','id':odd,'left':parity,'right':one}])
    sticky_or_odd=_choose(region,ident,final_sticky,true,odd,'bool')
    round_up=_choose(region,ident,final_last,sticky_or_odd,false,'bool')
    rounded=ident(); significand=_choose(region,ident,round_up,rounded,end,'bigint',[{'op':'add','id':rounded,'left':end,'right':one}])
    initial=unsigned_u64_to_f64(region,ident,significand)
    ftwo=ident();region.append({'op':'f64','id':ftwo,'bits':'4000000000000000'})
    v, n, result, ignored, positive, doubled, dec = (ident() for _ in range(7))
    region.append({'op':'loop','state':[{'id':v,'initial':initial,'result':result},{'id':n,'initial':exponent,'result':ignored}],'condition':[{'op':'lt','id':positive,'left':izero,'right':n}],'test':positive,'body':[{'op':'f64Mul','id':doubled,'left':v,'right':ftwo},{'op':'sub','id':dec,'left':n,'right':ione}],'next':[doubled,dec]})
    infinity, overflow=ident(),ident();region.extend([{'op':'f64','id':infinity,'bits':'7ff0000000000000'},{'op':'f64Eq','id':overflow,'left':result,'right':infinity},{'op':'if','condition':overflow,'then':overflow_body if overflow_body is not None else [{'op':'throw','type':'python.OverflowError'}],'else':[]}])
    signed=ident();return _choose(region,ident,negative,signed,result,'f64',[{'op':'f64Neg','id':signed,'value':result}])


def f64_to_i32_checked(region, ident, value, *, invalid_body):
    """Truncate binary64 to i32; use invalid_body for NaN and out-of-range."""
    lower, upper, above, below = (ident() for _ in range(4))
    region.extend([
        {'op':'f64','id':lower,'bits':'c1e0000000200000'},
        {'op':'f64','id':upper,'bits':'41e0000000000000'},
        {'op':'f64Gt','id':above,'left':value,'right':lower},
        {'op':'f64Lt','id':below,'left':value,'right':upper},
    ])
    false=ident();region.append({'op':'const','id':false,'type':{'kind':'bool'},'value':False})
    valid=_choose(region,ident,above,below,false,'bool')
    invalid=ident();region.extend([{'op':'not','id':invalid,'value':valid},{'op':'if','condition':invalid,'then':invalid_body,'else':[]}])
    fzero, izero, itwo, ftwo, negative = (ident() for _ in range(5))
    region.extend([
        {'op':'f64','id':fzero,'bits':'0000000000000000'},
        {'op':'const','id':izero,'type':{'kind':'i64'},'value':'0'},
        {'op':'const','id':itwo,'type':{'kind':'i64'},'value':'2'},
        {'op':'f64','id':ftwo,'bits':'4000000000000000'},
        {'op':'f64Lt','id':negative,'left':value,'right':fzero},
    ])
    negated=ident();magnitude=_choose(region,ident,negative,negated,value,'f64',[{'op':'f64Neg','id':negated,'value':value}])
    step=ident();region.append({'op':'const','id':step,'type':{'kind':'i64'},'value':'2147483648'})
    rem, power, weight, acc, final_rem, final_power, final_weight, result = (ident() for _ in range(8))
    active, sufficient, reduced, incremented, halfpower, halfweight = (ident() for _ in range(6))
    body=[{'op':'f64Ge','id':sufficient,'left':rem,'right':power}]
    next_rem=_choose(body,ident,sufficient,reduced,rem,'f64',[{'op':'f64Sub','id':reduced,'left':rem,'right':power}])
    next_acc=_choose(body,ident,sufficient,incremented,acc,'i64',[{'op':'add','id':incremented,'left':acc,'right':weight}])
    body.extend([{'op':'f64DivIEEE','id':halfpower,'left':power,'right':ftwo},{'op':'div','id':halfweight,'left':weight,'right':itwo}])
    region.append({'op':'loop','state':[{'id':rem,'initial':magnitude,'result':final_rem},{'id':power,'initial':upper,'result':final_power},{'id':weight,'initial':step,'result':final_weight},{'id':acc,'initial':izero,'result':result}],'condition':[{'op':'lt','id':active,'left':izero,'right':weight}],'test':active,'body':body,'next':[next_rem,halfpower,halfweight,next_acc]})
    neg_result=ident();signed=_choose(region,ident,negative,neg_result,result,'i64',[{'op':'sub','id':neg_result,'left':izero,'right':result}])
    output=ident();region.append({'op':'i64ToI32','id':output,'value':signed});return output


def f64_to_bigint_finite(region, ident, value):
    """Truncate finite binary64 into bigint; return result, fraction and sign."""
    fzero, fone, ftwo, bzero, bone, btwo, negative = (ident() for _ in range(7))
    region.extend([
        {'op':'f64','id':fzero,'bits':'0000000000000000'},
        {'op':'f64','id':fone,'bits':'3ff0000000000000'},
        {'op':'f64','id':ftwo,'bits':'4000000000000000'},
        {'op':'const','id':bzero,'type':{'kind':'bigint'},'value':'0'},
        {'op':'const','id':bone,'type':{'kind':'bigint'},'value':'1'},
        {'op':'const','id':btwo,'type':{'kind':'bigint'},'value':'2'},
        {'op':'f64Lt','id':negative,'left':value,'right':fzero},
    ])
    negated=ident();magnitude=_choose(region,ident,negative,negated,value,'f64',[{'op':'f64Neg','id':negated,'value':value}])
    power, weight, top, top_weight, next_power, advance, next_weight = (ident() for _ in range(7))
    region.append({'op':'loop','state':[{'id':power,'initial':fone,'result':top},{'id':weight,'initial':bone,'result':top_weight}],
        'condition':[{'op':'f64Mul','id':next_power,'left':power,'right':ftwo},{'op':'f64Ge','id':advance,'left':magnitude,'right':next_power}],
        'test':advance,'body':[{'op':'mul','id':next_weight,'left':weight,'right':btwo}],
        'next':[next_power,next_weight]})
    remaining, bit_power, bit_weight, accum, remainder, ignored_power, ignored_weight, result = (ident() for _ in range(8))
    active, eligible, reduced, added, half_power, half_weight = (ident() for _ in range(6))
    body=[{'op':'f64Ge','id':eligible,'left':remaining,'right':bit_power}]
    next_rem=_choose(body,ident,eligible,reduced,remaining,'f64',[{'op':'f64Sub','id':reduced,'left':remaining,'right':bit_power}])
    next_acc=_choose(body,ident,eligible,added,accum,'bigint',[{'op':'add','id':added,'left':accum,'right':bit_weight}])
    body.extend([{'op':'f64DivIEEE','id':half_power,'left':bit_power,'right':ftwo},{'op':'floorDiv','id':half_weight,'left':bit_weight,'right':btwo}])
    region.append({'op':'loop','state':[{'id':remaining,'initial':magnitude,'result':remainder},{'id':bit_power,'initial':top,'result':ignored_power},{'id':bit_weight,'initial':top_weight,'result':ignored_weight},{'id':accum,'initial':bzero,'result':result}],
        'condition':[{'op':'lt','id':active,'left':bzero,'right':bit_weight}],'test':active,'body':body,'next':[next_rem,half_power,half_weight,next_acc]})
    neg_result=ident();signed=_choose(region,ident,negative,neg_result,result,'bigint',[{'op':'sub','id':neg_result,'left':bzero,'right':result}])
    exact, fractional = ident(),ident();region.extend([{'op':'f64Eq','id':exact,'left':remainder,'right':fzero},{'op':'not','id':fractional,'value':exact}])
    return signed,fractional,negative


def compare_bigint_f64(region, ident, integer, floating, operator):
    """Python exact int/float comparison, including NaN and infinities."""
    if operator not in ('eq','ne','lt','le','gt','ge'): raise ValueError('comparison operator')
    true,false,nan_test,is_nan,infinity,neg_infinity,is_pos_inf,is_neg_inf=(ident() for _ in range(8))
    region.extend([
        {'op':'const','id':true,'type':{'kind':'bool'},'value':True},
        {'op':'const','id':false,'type':{'kind':'bool'},'value':False},
        {'op':'f64Eq','id':nan_test,'left':floating,'right':floating},
        {'op':'not','id':is_nan,'value':nan_test},
        {'op':'f64','id':infinity,'bits':'7ff0000000000000'},
        {'op':'f64','id':neg_infinity,'bits':'fff0000000000000'},
        {'op':'f64Eq','id':is_pos_inf,'left':floating,'right':infinity},
        {'op':'f64Eq','id':is_neg_inf,'left':floating,'right':neg_infinity},
    ])
    finite=[];trunc,fraction,negative=f64_to_bigint_finite(finite,ident,floating)
    eq,less,greater=(ident() for _ in range(3));finite.extend([{'op':'eq','id':eq,'left':integer,'right':trunc},{'op':'lt','id':less,'left':integer,'right':trunc},{'op':'lt','id':greater,'left':trunc,'right':integer}])
    not_negative=ident();finite.append({'op':'not','id':not_negative,'value':negative})
    positive_fraction=_choose(finite,ident,fraction,not_negative,false,'bool')
    negative_fraction=_choose(finite,ident,fraction,negative,false,'bool')
    same_less=_choose(finite,ident,eq,positive_fraction,false,'bool')
    same_greater=_choose(finite,ident,eq,negative_fraction,false,'bool')
    lt=_choose(finite,ident,less,true,same_less,'bool')
    gt=_choose(finite,ident,greater,true,same_greater,'bool')
    no_fraction=ident();finite.append({'op':'not','id':no_fraction,'value':fraction})
    equal=_choose(finite,ident,eq,no_fraction,false,'bool')
    result={'eq':equal,'lt':lt,'gt':gt}.get(operator)
    if operator in ('ne','le','ge'):
        result=ident();finite.append({'op':'not','id':result,'value':{'ne':equal,'le':gt,'ge':lt}[operator]})
    neg_inf_result=true if operator in ('ne','gt','ge') else false
    pos_inf_result=true if operator in ('ne','lt','le') else false
    non_pos=[];non_pos_value=_choose(non_pos,ident,is_neg_inf,neg_inf_result,result,'bool',no_body=finite)
    non_nan=[];non_nan_value=_choose(non_nan,ident,is_pos_inf,pos_inf_result,non_pos_value,'bool',no_body=non_pos)
    return _choose(region,ident,is_nan,true if operator=='ne' else false,non_nan_value,'bool',no_body=non_nan)


def f64_to_i64_checked(region, ident, value, *, invalid_body):
    """Truncate binary64 to i64; use invalid_body for NaN and out-of-range."""
    lower, upper, above, below, false = (ident() for _ in range(5))
    region.extend([
        {'op':'f64','id':lower,'bits':'c3e0000000000000'},
        {'op':'f64','id':upper,'bits':'43e0000000000000'},
        {'op':'f64Ge','id':above,'left':value,'right':lower},
        {'op':'f64Lt','id':below,'left':value,'right':upper},
        {'op':'const','id':false,'type':{'kind':'bool'},'value':False},
    ])
    valid=_choose(region,ident,above,below,false,'bool')
    invalid=ident();region.extend([{'op':'not','id':invalid,'value':valid},{'op':'if','condition':invalid,'then':invalid_body,'else':[]}])
    fzero, izero, itwo, ftwo, negative, step = (ident() for _ in range(6))
    region.extend([
        {'op':'f64','id':fzero,'bits':'0000000000000000'},
        {'op':'const','id':izero,'type':{'kind':'i64'},'value':'0'},
        {'op':'const','id':itwo,'type':{'kind':'i64'},'value':'2'},
        {'op':'f64','id':ftwo,'bits':'4000000000000000'},
        {'op':'f64Lt','id':negative,'left':value,'right':fzero},
        {'op':'const','id':step,'type':{'kind':'i64'},'value':'-9223372036854775808'},
    ])
    negated=ident();magnitude=_choose(region,ident,negative,negated,value,'f64',[{'op':'f64Neg','id':negated,'value':value}])
    rem, power, weight, acc, final_rem, final_power, final_weight, result = (ident() for _ in range(8))
    active, sufficient, reduced, incremented, halfpower, halfweight = (ident() for _ in range(6))
    body=[{'op':'f64Ge','id':sufficient,'left':rem,'right':power}]
    next_rem=_choose(body,ident,sufficient,reduced,rem,'f64',[{'op':'f64Sub','id':reduced,'left':rem,'right':power}])
    next_acc=_choose(body,ident,sufficient,incremented,acc,'i64',[{'op':'add','id':incremented,'left':acc,'right':weight}])
    body.extend([{'op':'f64DivIEEE','id':halfpower,'left':power,'right':ftwo},{'op':'div','id':halfweight,'left':weight,'right':itwo}])
    region.append({'op':'loop','state':[{'id':rem,'initial':magnitude,'result':final_rem},{'id':power,'initial':upper,'result':final_power},{'id':weight,'initial':step,'result':final_weight},{'id':acc,'initial':izero,'result':result}],'condition':[{'op':'lt','id':active,'left':weight,'right':izero}],'test':active,'body':body,'next':[next_rem,halfpower,halfweight,next_acc]})
    positive=ident();return _choose(region,ident,negative,result,positive,'i64',no_body=[{'op':'sub','id':positive,'left':izero,'right':result}])


def f64_to_unsigned_checked(region, ident, value, bits, *, invalid_body):
    """Truncate finite binary64 to a bounded unsigned bigint."""
    if bits not in (8,16,32,64): raise ValueError('unsigned width')
    import struct
    lower, upper, above, below, false = (ident() for _ in range(5))
    region.extend([
        {'op':'f64','id':lower,'bits':'bff0000000000000'},
        {'op':'f64','id':upper,'bits':struct.pack('>d',float(1 << bits)).hex()},
        {'op':'f64Gt','id':above,'left':value,'right':lower},
        {'op':'f64Lt','id':below,'left':value,'right':upper},
        {'op':'const','id':false,'type':{'kind':'bool'},'value':False},
    ])
    valid=_choose(region,ident,above,below,false,'bool')
    invalid=ident();region.extend([{'op':'not','id':invalid,'value':valid},{'op':'if','condition':invalid,'then':invalid_body,'else':[]}])
    result,_,_=f64_to_bigint_finite(region,ident,value)
    return result


def f64_to_java_integer(region, ident, value, kind):
    """Java narrowing: NaN -> 0, saturate infinities/range, else truncate."""
    if kind not in ('i32','i64'): raise ValueError('Java integer kind')
    width=32 if kind=='i32' else 64
    import struct
    fmax,fmin,high,low,self_eq,nan,zero,maximum,minimum=(ident() for _ in range(9))
    region.extend([
        {'op':'f64','id':fmax,'bits':struct.pack('>d',float(1 << (width-1))).hex()},
        {'op':'f64','id':fmin,'bits':struct.pack('>d',-float(1 << (width-1))).hex()},
        {'op':'f64Ge','id':high,'left':value,'right':fmax},
        {'op':'f64Le','id':low,'left':value,'right':fmin},
        {'op':'f64Eq','id':self_eq,'left':value,'right':value},
        {'op':'not','id':nan,'value':self_eq},
        {'op':'const','id':zero,'type':{'kind':kind},'value':'0'},
        {'op':'const','id':maximum,'type':{'kind':kind},'value':str((1 << (width-1))-1)},
        {'op':'const','id':minimum,'type':{'kind':kind},'value':str(-(1 << (width-1)))},
    ])
    finite=[];lower=f64_to_i32_checked if kind=='i32' else f64_to_i64_checked
    truncated=lower(finite,ident,value,invalid_body=[{'op':'throw','type':'java.InvalidFloatConversion'}])
    non_high=[];non_high_value=_choose(non_high,ident,low,minimum,truncated,kind,no_body=finite)
    non_nan=[];non_nan_value=_choose(non_nan,ident,high,maximum,non_high_value,kind,no_body=non_high)
    return _choose(region,ident,nan,zero,non_nan_value,kind,no_body=non_nan)
