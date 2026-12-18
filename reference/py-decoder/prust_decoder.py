"""Independent P-Rust v0.2 decoder primitives; work in progress."""

class FormatError(ValueError):
    pass

class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, n):
        if n < 0 or n > len(self.data) - self.pos:
            raise FormatError("truncated")
        start = self.pos
        self.pos += n
        return bytes(self.data[start:self.pos])

    def u(self):
        value = 0
        for i in range(10):
            byte = self.take(1)[0]
            if i == 9 and byte > 1:
                raise FormatError("ULEB overflow")
            value |= (byte & 127) << (7 * i)
            if byte < 128:
                if i and byte == 0:
                    raise FormatError("noncanonical ULEB")
                return value
        raise FormatError("overlong ULEB")

    def bytes(self):
        return self.take(self.u())

    def text(self):
        try:
            return self.bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError("invalid UTF-8") from exc

    def finish(self):
        if self.pos != len(self.data):
            raise FormatError("trailing bytes")


def encode_u(value):
    if not 0 <= value < (1 << 64):
        raise FormatError("integer out of range")
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)

def framed(value):
    return encode_u(len(value)) + value

def tree_digest(entries):
    """Hash (path bytes, type, mode, content digest or link target)."""
    import hashlib
    encoded = bytearray(b"PRUST-TREE-02\0")
    encoded.extend(encode_u(len(entries)))
    previous = None
    for path, kind, mode, value in entries:
        if not path or b"\0" in path or any(x in (b"", b".", b"..") for x in path.split(b"/")):
            raise FormatError("invalid path")
        if previous is not None and previous >= path:
            raise FormatError("path order")
        if kind not in (0, 1, 2) or not 0 <= mode <= 4095:
            raise FormatError("entry type or mode")
        if (kind == 0 and len(value) != 32) or (kind == 1 and value != b""):
            raise FormatError("invalid entry value")
        if kind == 2 and (not value or b"\0" in value):
            raise FormatError("invalid link target")
        encoded.extend(framed(path))
        encoded.extend(encode_u(kind))
        encoded.extend(encode_u(mode & 0o111))
        if kind == 0:
            encoded.extend(value)
        elif kind == 2:
            encoded.extend(framed(value))
        previous = path
    return hashlib.sha256(encoded).digest()
