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
