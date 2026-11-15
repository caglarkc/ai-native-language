"""Reusable P/0.2 lowering for bounded, contiguous array ranges.

The caller evaluates source expressions first and supplies integer values and
an i32 logical length. Operations preserve the backing array identity when
mutating; they do not claim native allocation or garbage-collection parity.
"""


def _choose(region, ident, condition, yes_value, no_value, kind, yes_body=(), no_body=()):
    entry, yes, no, result = (ident() for _ in range(4))
    blocks = [
        {'id': entry, 'params': [], 'body': [], 'term': {'kind': 'branch', 'condition': condition, 'trueTarget': yes, 'trueArgs': [], 'falseTarget': no, 'falseArgs': []}},
        {'id': yes, 'params': [], 'body': list(yes_body), 'term': {'kind': 'yield', 'value': yes_value}},
        {'id': no, 'params': [], 'body': list(no_body), 'term': {'kind': 'yield', 'value': no_value}},
    ]
    blocks.sort(key=lambda block: block['id'])
    region.append({'op': 'cfg', 'id': result, 'type': {'kind': kind}, 'entry': entry, 'args': [], 'blocks': blocks})
    return result


def normalize_bound(region, ident, value, kind, length):
    """Clamp an i32 or arbitrary bigint slice bound to [0, length]."""
    zero = ident()
    region.append({'op': 'const', 'id': zero, 'type': {'kind': kind}, 'value': '0'})
    limit = length
    if kind == 'bigint':
        limit = ident()
        region.append({'op': 'i32ToBigint', 'id': limit, 'value': length})
    negative, shifted = ident(), ident()
    region.append({'op': 'lt', 'id': negative, 'left': value, 'right': zero})
    value = _choose(region, ident, negative, shifted, value, kind,
                    [{'op': 'add', 'id': shifted, 'left': value, 'right': limit}])
    below = ident()
    region.append({'op': 'lt', 'id': below, 'left': value, 'right': zero})
    value = _choose(region, ident, below, zero, value, kind)
    above = ident()
    region.append({'op': 'lt', 'id': above, 'left': limit, 'right': value})
    value = _choose(region, ident, above, limit, value, kind)
    if kind == 'bigint':
        converted = ident()
        region.append({'op': 'bigintToIndex', 'id': converted, 'value': value})
        value = converted
    return value


def ordered_end(region, ident, start, end):
    before = ident()
    region.append({'op': 'lt', 'id': before, 'left': end, 'right': start})
    return _choose(region, ident, before, start, end, 'i32')


def copy_range(region, ident, array, element, start, end):
    size, result, zero, one, index, final, test, physical, value, next_index = (ident() for _ in range(10))
    region.extend([
        {'op': 'sub', 'id': size, 'left': end, 'right': start},
        {'op': 'arrayNew', 'id': result, 'element': element, 'length': size},
        {'op': 'const', 'id': zero, 'type': {'kind': 'i32'}, 'value': '0'},
        {'op': 'const', 'id': one, 'type': {'kind': 'i32'}, 'value': '1'},
        {'op': 'loop', 'state': [{'id': index, 'initial': zero, 'result': final}],
         'condition': [{'op': 'lt', 'id': test, 'left': index, 'right': size}], 'test': test,
         'body': [{'op': 'add', 'id': physical, 'left': start, 'right': index},
                  {'op': 'arrayLoad', 'id': value, 'array': array, 'index': physical},
                  {'op': 'arrayStore', 'array': result, 'index': index, 'value': value},
                  {'op': 'add', 'id': next_index, 'left': index, 'right': one}], 'next': [next_index]},
    ])
    return result, size


def delete_range(region, ident, array, length, start, end):
    """Delete [start,end) in place; return the new logical length."""
    zero, one, removed, source, destination, source_final, destination_final, test, value, next_source, next_destination, count, count_final, count_test, next_count, new_length = (ident() for _ in range(16))
    active = ident()
    region.extend([
        {'op': 'const', 'id': zero, 'type': {'kind': 'i32'}, 'value': '0'},
        {'op': 'const', 'id': one, 'type': {'kind': 'i32'}, 'value': '1'},
        {'op': 'sub', 'id': removed, 'left': end, 'right': start},
        {'op': 'lt', 'id': active, 'left': zero, 'right': removed},
        {'op': 'if', 'condition': active, 'then': [
        {'op': 'loop', 'state': [{'id': source, 'initial': end, 'result': source_final}, {'id': destination, 'initial': start, 'result': destination_final}],
         'condition': [{'op': 'lt', 'id': test, 'left': source, 'right': length}], 'test': test,
         'body': [{'op': 'arrayLoad', 'id': value, 'array': array, 'index': source}, {'op': 'arrayStore', 'array': array, 'index': destination, 'value': value},
                  {'op': 'add', 'id': next_source, 'left': source, 'right': one}, {'op': 'add', 'id': next_destination, 'left': destination, 'right': one}], 'next': [next_source, next_destination]},
        {'op': 'loop', 'state': [{'id': count, 'initial': removed, 'result': count_final}],
         'condition': [{'op': 'lt', 'id': count_test, 'left': zero, 'right': count}], 'test': count_test,
         'body': [{'op': 'arrayPop', 'array': array}, {'op': 'sub', 'id': next_count, 'left': count, 'right': one}], 'next': [next_count]},
        ], 'else': []},
        {'op': 'sub', 'id': new_length, 'left': length, 'right': removed},
    ])
    return new_length


def replace_range(region, ident, array, length, start, end, snapshot, count):
    """Replace a contiguous range with a previously snapshotted array."""
    base = delete_range(region, ident, array, length, start, end)
    zero, one, index, final, test, value, next_index = (ident() for _ in range(7))
    region.extend([
        {'op': 'const', 'id': zero, 'type': {'kind': 'i32'}, 'value': '0'},
        {'op': 'const', 'id': one, 'type': {'kind': 'i32'}, 'value': '1'},
        {'op': 'loop', 'state': [{'id': index, 'initial': zero, 'result': final}],
         'condition': [{'op': 'lt', 'id': test, 'left': index, 'right': count}], 'test': test,
         'body': [{'op': 'arrayLoad', 'id': value, 'array': snapshot, 'index': index},
                  {'op': 'arrayAppend', 'array': array, 'value': value},
                  {'op': 'add', 'id': next_index, 'left': index, 'right': one}], 'next': [next_index]},
    ])
    cursor, cursor_final, shifting, previous, physical, old = (ident() for _ in range(6))
    shift_loop={'op': 'loop', 'state': [{'id': cursor, 'initial': base, 'result': cursor_final}],
                'condition': [{'op': 'lt', 'id': shifting, 'left': start, 'right': cursor}], 'test': shifting,
                'body': [{'op': 'sub', 'id': previous, 'left': cursor, 'right': one},
                         {'op': 'add', 'id': physical, 'left': previous, 'right': count},
                         {'op': 'arrayLoad', 'id': old, 'array': array, 'index': previous},
                         {'op': 'arrayStore', 'array': array, 'index': physical, 'value': old}], 'next': [previous]}
    index, final, test, physical, value, next_index, size, active = (ident() for _ in range(8))
    write_loop={'op': 'loop', 'state': [{'id': index, 'initial': zero, 'result': final}],
                'condition': [{'op': 'lt', 'id': test, 'left': index, 'right': count}], 'test': test,
                'body': [{'op': 'add', 'id': physical, 'left': start, 'right': index},
                         {'op': 'arrayLoad', 'id': value, 'array': snapshot, 'index': index},
                         {'op': 'arrayStore', 'array': array, 'index': physical, 'value': value},
                         {'op': 'add', 'id': next_index, 'left': index, 'right': one}], 'next': [next_index]}
    region.extend([{'op':'lt','id':active,'left':zero,'right':count},
                   {'op':'if','condition':active,'then':[shift_loop,write_loop],'else':[]},
                   {'op':'add','id':size,'left':base,'right':count}])
    return size


def normalize_reverse_bound(region, ident, value, kind, length):
    """Clamp an explicit negative-step bound to [-1, length-1]."""
    zero, minus_one = ident(), ident()
    region.extend([{'op':'const','id':zero,'type':{'kind':kind},'value':'0'},
                   {'op':'const','id':minus_one,'type':{'kind':kind},'value':'-1'}])
    limit=length
    if kind=='bigint':
        limit=ident();region.append({'op':'i32ToBigint','id':limit,'value':length})
    maximum=ident();region.append({'op':'add','id':maximum,'left':limit,'right':minus_one})
    negative,shifted=ident(),ident();region.append({'op':'lt','id':negative,'left':value,'right':zero})
    value=_choose(region,ident,negative,shifted,value,kind,[{'op':'add','id':shifted,'left':value,'right':limit}])
    below=ident();region.append({'op':'lt','id':below,'left':value,'right':minus_one});value=_choose(region,ident,below,minus_one,value,kind)
    above=ident();region.append({'op':'lt','id':above,'left':maximum,'right':value});value=_choose(region,ident,above,maximum,value,kind)
    if kind=='bigint':
        converted=ident();region.append({'op':'bigintToIndex','id':converted,'value':value});value=converted
    return value


def _stride_condition(ident, cursor, end, step, test):
    if not isinstance(step,tuple): return [{'op':'lt','id':test,'left':cursor if step>0 else end,'right':end if step>0 else cursor}]
    positive=step[1];forward=ident();backward=ident();entry=ident();yes=ident();no=ident()
    blocks=[{'id':entry,'params':[],'body':[],'term':{'kind':'branch','condition':positive,'trueTarget':yes,'trueArgs':[],'falseTarget':no,'falseArgs':[]}},{'id':yes,'params':[],'body':[{'op':'lt','id':forward,'left':cursor,'right':end}],'term':{'kind':'yield','value':forward}},{'id':no,'params':[],'body':[{'op':'lt','id':backward,'left':end,'right':cursor}],'term':{'kind':'yield','value':backward}}];blocks.sort(key=lambda b:b['id'])
    return [{'op':'cfg','id':test,'type':{'kind':'bool'},'entry':entry,'args':[],'blocks':blocks}]


def _stride_delta(region, ident, step):
    if isinstance(step,tuple): return step[0]
    delta=ident();region.append({'op':'const','id':delta,'type':{'kind':'i32'},'value':str(step)});return delta


def stride_copy(region, ident, array, element, start, end, step):
    """Copy a proved i32-indexed progression into a new dynamic-length array."""
    zero,one,delta,result,cursor,count,cursor_final,count_final,test,value,next_cursor,next_count=(ident() for _ in range(12))
    delta=_stride_delta(region,ident,step)
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},
                   {'op':'arrayNew','id':result,'element':element,'length':zero},
                   {'op':'loop','state':[{'id':cursor,'initial':start,'result':cursor_final},{'id':count,'initial':zero,'result':count_final}],
                    'condition':_stride_condition(ident,cursor,end,step,test),'test':test,
                    'body':[{'op':'arrayLoad','id':value,'array':array,'index':cursor},{'op':'arrayAppend','array':result,'value':value},
                            {'op':'add','id':next_cursor,'left':cursor,'right':delta},{'op':'add','id':next_count,'left':count,'right':one}],
                    'next':[next_cursor,next_count]}])
    return result,count_final


def stride_unicode(region, ident, text, start, end, step):
    """Copy Unicode code points along a proved i32-indexed progression."""
    empty,delta,cursor,result_cursor,value,result_value,test,point,next_cursor,next_value=(ident() for _ in range(10))
    delta=_stride_delta(region,ident,step)
    region.extend([{'op':'unicode','id':empty,'points':[]},
                   {'op':'loop','state':[{'id':cursor,'initial':start,'result':result_cursor},{'id':value,'initial':empty,'result':result_value}],
                    'condition':_stride_condition(ident,cursor,end,step,test),'test':test,
                    'body':[{'op':'unicodeAt','id':point,'text':text,'index':cursor},
                            {'op':'unicodeConcat','id':next_value,'left':value,'right':point},
                            {'op':'add','id':next_cursor,'left':cursor,'right':delta}],
                    'next':[next_cursor,next_value]}])
    return result_value


def delete_stride(region, ident, array, length, start, end, step):
    """Delete a proved progression in one stable compaction pass."""
    zero,one,delta,mask,cursor,cursor_final,count,count_final,test,next_cursor,next_count,truth=(ident() for _ in range(12))
    delta=_stride_delta(region,ident,step)
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},
                   {'op':'const','id':truth,'type':{'kind':'bool'},'value':True},
                   {'op':'arrayNew','id':mask,'element':{'kind':'bool'},'length':length},
                   {'op':'loop','state':[{'id':cursor,'initial':start,'result':cursor_final},{'id':count,'initial':zero,'result':count_final}],
                    'condition':_stride_condition(ident,cursor,end,step,test),'test':test,
                    'body':[{'op':'arrayStore','array':mask,'index':cursor,'value':truth},
                            {'op':'add','id':next_cursor,'left':cursor,'right':delta},
                            {'op':'add','id':next_count,'left':count,'right':one}], 'next':[next_cursor,next_count]}])
    read,write,read_final,write_final,condition,selected,item,incremented,next_write,next_read=(ident() for _ in range(10))
    keep=[{'op':'arrayLoad','id':item,'array':array,'index':read}, {'op':'arrayStore','array':array,'index':write,'value':item},
          {'op':'add','id':incremented,'left':write,'right':one}]
    branch=[];next_write=_choose(branch,ident,selected,write,incremented,'i32',no_body=keep)
    compact={'op':'loop','state':[{'id':read,'initial':zero,'result':read_final},{'id':write,'initial':zero,'result':write_final}],
             'condition':[{'op':'lt','id':condition,'left':read,'right':length}],'test':condition,
             'body':[{'op':'arrayLoad','id':selected,'array':mask,'index':read},*branch,{'op':'add','id':next_read,'left':read,'right':one}],
             'next':[next_read,next_write]}
    remaining,remaining_final,rem_test,next_remaining=(ident() for _ in range(4))
    shrink={'op':'loop','state':[{'id':remaining,'initial':count_final,'result':remaining_final}],
            'condition':[{'op':'lt','id':rem_test,'left':zero,'right':remaining}],'test':rem_test,
            'body':[{'op':'arrayPop','array':array},{'op':'sub','id':next_remaining,'left':remaining,'right':one}], 'next':[next_remaining]}
    active,new_length=ident(),ident()
    region.extend([{'op':'lt','id':active,'left':zero,'right':count_final},
                   {'op':'if','condition':active,'then':[compact,shrink],'else':[]},
                   {'op':'sub','id':new_length,'left':length,'right':count_final}])
    return new_length


def stride_count(region, ident, start, end, step):
    zero,one,delta,cursor,count,cursor_final,count_final,test,next_cursor,next_count=(ident() for _ in range(10))
    delta=_stride_delta(region,ident,step)
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},
                   {'op':'loop','state':[{'id':cursor,'initial':start,'result':cursor_final},{'id':count,'initial':zero,'result':count_final}],
                    'condition':_stride_condition(ident,cursor,end,step,test),'test':test,
                    'body':[{'op':'add','id':next_cursor,'left':cursor,'right':delta},{'op':'add','id':next_count,'left':count,'right':one}],
                    'next':[next_cursor,next_count]}])
    return count_final


def stride_write(region, ident, array, snapshot, start, end, step):
    zero,one,delta,cursor,index,cursor_final,index_final,test,value,next_cursor,next_index=(ident() for _ in range(11))
    delta=_stride_delta(region,ident,step)
    region.extend([{'op':'const','id':zero,'type':{'kind':'i32'},'value':'0'},
                   {'op':'const','id':one,'type':{'kind':'i32'},'value':'1'},
                   {'op':'loop','state':[{'id':cursor,'initial':start,'result':cursor_final},{'id':index,'initial':zero,'result':index_final}],
                    'condition':_stride_condition(ident,cursor,end,step,test),'test':test,
                    'body':[{'op':'arrayLoad','id':value,'array':snapshot,'index':index},{'op':'arrayStore','array':array,'index':cursor,'value':value},
                            {'op':'add','id':next_cursor,'left':cursor,'right':delta},{'op':'add','id':next_index,'left':index,'right':one}],
                    'next':[next_cursor,next_index]}])
