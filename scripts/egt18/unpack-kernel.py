"""Extract only a bounded, pinned Alpine EFI zboot gzip payload."""
import hashlib
from pathlib import Path
import struct
import sys
import zlib

source, destination = map(Path, sys.argv[1:])
def require(condition, message):
    if not condition:
        raise ValueError(message)

require(source.stat().st_size == 11076096, 'kernel file size')
data = source.read_bytes()
require(hashlib.sha256(data).hexdigest() == '76c75d9e2f489ff3616ab70108891d4a5966e5dd96065a4bd17f0738c213e85a', 'kernel hash')
require(data[:2] == b'MZ' and data[4:8] == b'zimg' and data[24:28] == b'gzip', 'zboot header')
offset, size = struct.unpack_from('<II', data, 8)
require(64 <= offset and 0 < size <= len(data) - offset, 'payload bounds')
decoder = zlib.decompressobj(31)
raw = decoder.decompress(data[offset:offset + size], 128 * 1024 * 1024 + 1)
require(len(raw) <= 128 * 1024 * 1024 and decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail, 'gzip bounds')
require(raw[56:60] == b'ARMd', 'ARM64 header')
require(hashlib.sha256(raw).hexdigest() == '9704c5270982d8e4fabf85a9aa3a0457c130c582be47ec1b8396e784486a779a', 'raw hash')
destination.write_bytes(raw)
