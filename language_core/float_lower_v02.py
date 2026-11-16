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


def bigint_to_f64(region, ident, value, *, overflow_body=None):
    """Convert bigint to binary64, raising Python OverflowError on overflow."""
    zero, one, two, threshold, izero, ione, false, true, negative = (ident() for _ in range(9))
    region.extend([
        {'op':'const','id':zero,'type':{'kind':'bigint'},'value':'0'},
        {'op':'const','id':one,'type':{'kind':'bigint'},'value':'1'},
        {'op':'const','id':two,'type':{'kind':'bigint'},'value':'2'},
        {'op':'const','id':threshold,'type':{'kind':'bigint'},'value':'9007199254740992'},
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
