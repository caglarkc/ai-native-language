"""Reusable P/0.2 lowering for bounded, contiguous array ranges.

The caller evaluates source expressions first and supplies integer values and
an i32 logical length. Operations preserve the backing array identity when
mutating; they do not claim native allocation or garbage-collection parity.
"""


def _choose(region, ident, condition, yes_value, no_value, kind, yes_body=()):
    entry, yes, no, result = (ident() for _ in range(4))
    blocks = [
        {'id': entry, 'params': [], 'body': [], 'term': {'kind': 'branch', 'condition': condition, 'trueTarget': yes, 'trueArgs': [], 'falseTarget': no, 'falseArgs': []}},
        {'id': yes, 'params': [], 'body': list(yes_body), 'term': {'kind': 'yield', 'value': yes_value}},
        {'id': no, 'params': [], 'body': [], 'term': {'kind': 'yield', 'value': no_value}},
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
