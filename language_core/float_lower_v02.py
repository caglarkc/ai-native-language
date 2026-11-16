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
