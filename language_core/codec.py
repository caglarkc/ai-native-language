"""AIPRG01 bounded container codec and strict JSON primitives."""
import hashlib
import json
import struct

MAGIC = b'AIPRG01\n'
MAX_PACKAGE = 256 * 1024 * 1024
MAX_SECTION = 128 * 1024 * 1024
MAX_DEPTH = 128

class CoreError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)

def fail(code, message):
    raise CoreError(code, message)

def _walk(value, depth=0):
    if depth > MAX_DEPTH:
        fail('RESOURCE_LIMIT', 'JSON nesting limit')
    if isinstance(value, str):
        if any(0xd800 <= ord(c) <= 0xdfff for c in value):
            fail('INVALID_FORMAT', 'invalid Unicode scalar')
    elif isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str): fail('INVALID_FORMAT', 'object key must be a string')
            _walk(k, depth + 1); _walk(v, depth + 1)
    elif isinstance(value, list):
        for v in value: _walk(v, depth + 1)
    elif value is None or type(value) in (bool, int):
        if type(value) is int and value < 0: fail('INVALID_FORMAT', 'negative JSON integer')
    else: fail('INVALID_FORMAT', 'unsupported JSON value')

def canonical(value):
    _walk(value)
    def write(v):
        if isinstance(v, str):
            return '"' + ''.join('\\"' if c == '"' else '\\\\' if c == '\\' else ('\\u%04x' % ord(c)) if ord(c) < 32 else c for c in v) + '"'
        if isinstance(v, dict): return '{' + ','.join(write(k)+':'+write(v[k]) for k in sorted(v)) + '}'
        if isinstance(v, list): return '[' + ','.join(map(write, v)) + ']'
        if v is None: return 'null'
        if v is True: return 'true'
        if v is False: return 'false'
        return str(v)
    return write(value).encode('utf-8')

def parse(data):
    if len(data) > MAX_SECTION: fail('RESOURCE_LIMIT', 'JSON payload limit')
    def pairs(items):
        d = {}
        for k, v in items:
            if k in d: fail('INVALID_FORMAT', 'duplicate JSON key')
            d[k] = v
        return d
    def reject(_): fail('INVALID_FORMAT', 'non-integer JSON number')
    def integer(raw):
        if raw.startswith('-'): fail('INVALID_FORMAT', 'negative JSON integer')
        return int(raw)
    try:
        value = json.loads(data.decode('utf-8'), object_pairs_hook=pairs, parse_int=integer, parse_float=reject, parse_constant=reject)
        _walk(value)
        return value
    except CoreError: raise
    except (ValueError, UnicodeError, RecursionError) as e: raise CoreError('INVALID_FORMAT', 'invalid JSON') from e

def encode(sections):
    """Encode [(kind, flags, payload bytes)] without silently discarding opaque sections."""
    _sections(sections)
    out = bytearray(MAGIC + struct.pack('<HHI', 0, 1, len(sections)))
    for kind, flags, payload in sections:
        out.extend(struct.pack('<HHQ', kind, flags, len(payload)))
        out.extend(hashlib.sha256(payload).digest()); out.extend(payload)
        if len(out) + 40 > MAX_PACKAGE: fail('RESOURCE_LIMIT', 'package limit')
    out.extend(struct.pack('<Q', len(out) + 40))
    out.extend(hashlib.sha256(out).digest())
    return bytes(out)

def _sections(sections):
    if not isinstance(sections, (list, tuple)) or not 2 <= len(sections) <= 64: fail('INVALID_FORMAT', 'section count')
    last = 0
    for item in sections:
        if not isinstance(item, (list, tuple)) or len(item) != 3: fail('INVALID_FORMAT', 'section record')
        kind, flags, payload = item
        if type(kind) is not int or not 1 <= kind <= 65535 or kind <= last or type(flags) is not int or flags not in (0, 1): fail('INVALID_FORMAT', 'section ordering or flags')
        if not isinstance(payload, bytes): fail('INVALID_FORMAT', 'payload must be bytes')
        if len(payload) > MAX_SECTION: fail('RESOURCE_LIMIT', 'section limit')
        if kind <= 5 and flags != (1 if kind <= 2 else 0): fail('INVALID_FORMAT', 'known section flags')
        if kind > 5 and flags: fail('UNSUPPORTED_FEATURE', 'unknown critical section')
        if kind <= 5: parse(payload)
        last = kind
    if [x[0] for x in sections[:2]] != [1, 2]: fail('INVALID_FORMAT', 'manifest and P required')

def decode(data):
    if not isinstance(data, bytes): fail('INVALID_FORMAT', 'package must be bytes')
    if len(data) > MAX_PACKAGE: fail('RESOURCE_LIMIT', 'package limit')
    if len(data) < 56 or data[:8] != MAGIC: fail('INVALID_FORMAT', 'header')
    major, minor, count = struct.unpack_from('<HHI', data, 8)
    if (major, minor) != (0, 1): fail('UNSUPPORTED_VERSION', 'codec version')
    if not 2 <= count <= 64: fail('INVALID_FORMAT', 'section count')
    if struct.unpack_from('<Q', data, len(data)-40)[0] != len(data): fail('INVALID_FORMAT', 'package length')
    if hashlib.sha256(data[:-32]).digest() != data[-32:]: fail('INTEGRITY_FAILURE', 'package digest')
    offset = 16; sections = []
    for _ in range(count):
        if offset + 44 > len(data)-40: fail('INVALID_FORMAT', 'truncated section header')
        kind, flags, size = struct.unpack_from('<HHQ', data, offset); digest = data[offset+12:offset+44]; offset += 44
        if size > MAX_SECTION: fail('RESOURCE_LIMIT', 'section limit')
        if size > len(data)-40-offset: fail('INVALID_FORMAT', 'truncated section')
        payload = data[offset:offset+size]; offset += size
        if hashlib.sha256(payload).digest() != digest: fail('INTEGRITY_FAILURE', 'section digest')
        sections.append((kind, flags, payload))
    if offset != len(data)-40: fail('INVALID_FORMAT', 'trailing bytes')
    _sections(sections)
    return sections
