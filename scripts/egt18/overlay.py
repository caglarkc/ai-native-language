"""Produce an initramfs overlay containing one validated source file only."""
import gzip
import re
from manifest import apply_manifest

def _entry(name, data, mode, ino):
    name = name.encode('ascii') + b'\0'
    fields = (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
    header = b'070701' + b''.join(f'{field:08x}'.encode() for field in fields)
    item = header + name
    item += b'\0' * (-len(item) % 4)
    item += data
    return item + b'\0' * (-len(data) % 4)


def build_overlay(raw, nonce, fixture, revision, base, oracle):
    if not isinstance(nonce, str) or not re.fullmatch(r'[0-9a-f]{32}', nonce):
        raise ValueError('nonce')
    if not isinstance(oracle, bytes) or not 0 < len(oracle) <= 64 * 1024:
        raise ValueError('oracle size')
    oracle.decode('utf-8', 'strict')
    edited = apply_manifest(raw, base, fixture, revision)
    data = _entry('input', b'', 0o040755, 1)
    data += _entry('input/lib.rs', edited, 0o100444, 2)
    data += _entry('input/nonce', nonce.encode('ascii'), 0o100444, 4)
    data += _entry('input/oracle.rs', oracle, 0o100444, 5)
    data += _entry('TRAILER!!!', b'', 0, 3)
    return gzip.compress(data, mtime=0)
