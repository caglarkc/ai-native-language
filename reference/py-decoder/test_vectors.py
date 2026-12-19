"""Independent fixed-input package recipes and byte-edit checks."""
import hashlib
from pathlib import Path
import unittest
from prust_decoder import FormatError, decode_package

ROOT = Path(__file__).resolve().parents[2]
def get_vector(name):
    return bytes.fromhex((ROOT / "docs/spec/vectors" / (name + ".hex")).read_text())

def sha(data): return hashlib.sha256(data).digest()
def u(n):
    out = []
    while n >= 128:
        out.append((n & 127) | 128); n >>= 7
    return bytes(out + [n])
def field(data): return u(len(data)) + data

def large_packet(n):
    content = b"x" * n
    digest = sha(content)
    chunks = [content[:1048576]] + ([content[1048576:]] if n > 1048576 else [])
    sections = {i:b"\0" for i in list(range(2,13)) + [14]}
    sections[3] = b"\x01" + digest + u(n) + u(len(chunks)) + b"".join(sha(c) + field(c) for c in chunks)
    sections[4] = b"\x01" + field(b"large.bin") + b"\0" * 5 + digest
    tree_preimage = b"PRUST-TREE-02\0\x01" + field(b"large.bin") + b"\0\0" + digest
    ids = sorted(sections)
    prefix = (b"PRUST02\0\0\x02" + field(b"1") + field(b"1") + b"\x01" + sha(tree_preimage)
              + b"\0\x01" + field(b"x86_64-unknown-linux-gnu") + b"\0\0\0" + u(len(ids)))
    start = 0
    while True:
        offset = start
        directory = b""
        for kind in ids:
            value = sections[kind]
            directory += u(kind) + b"\x01" + u(offset) + u(len(value)) + sha(value)
            offset += len(value)
        new = len(prefix) + len(directory)
        if new == start: break
        start = new
    return prefix + directory + b"".join(sections[k] for k in ids)

def directory(package):
    # Independent offset walker over our frozen empty-rs and large recipes.
    pos = 47
    def read_u():
        nonlocal pos
        v = shift = 0
        while True:
            byte = package[pos]; pos += 1; v |= (byte & 127) << shift
            if byte < 128: return v
            shift += 7
    for _ in range(read_u()):
        n=read_u(); pos += n
    for _ in range(read_u()):
        n=read_u(); pos += n; read_u()
        for _ in range(2):
            for __ in range(read_u()): n=read_u(); pos += n
    count=read_u(); result={}
    for _ in range(count):
        kind=read_u(); read_u(); offpos=pos; off=read_u(); size=read_u(); hashpos=pos; pos += 32
        result[kind]=(off,size,hashpos,offpos)
    return result

def repair_section(package, kind):
    off,size,hashpos,_=directory(package)[kind]
    package[hashpos:hashpos+32]=sha(package[off:off+size])

class VectorTests(unittest.TestCase):
    def test_large(self):
        for n,size,packet_sha,tree_sha in [
            (1048576,1049240,"cca0462980cad0d75fa6a06c385724999ccec4359083a035e5a6acc59742fa3c","7b91d3f6fb3680512805d77e049351693c0d6b0506111479b7f32a5c1f16cb5c"),
            (1048577,1049274,"ba8e88a50b37949de16b294f6d3b0dc6770a72ed56709c88d6a64253c15a42f6","1c2a147f6f4edb610c4d143e3aa1da94389143be902ccdcda813b0faf3bb22c7")]:
            with self.subTest(n=n):
                packet=large_packet(n)
                self.assertEqual((len(packet),sha(packet).hex()),(size,packet_sha))
                decoded=decode_package(packet)
                self.assertEqual(decoded["tree_digest"].hex(),tree_sha)
                self.assertEqual(decoded["entries"][0]["content"],b"x"*n)

    def test_frozen_packets(self):
        expected = {
            "empty-project": [],
            "empty-rs-l2": [(b"e.rs", b"")],
            "raw-dir-symlink": [(b"d", None), (b"d/a", b"\xff"), (b"d/l", b"../a")],
            "mixed-core-l1": [(b"bom.rs", b"\xef\xbb\xbf"), (b"comment.rs", b"// hi\n"),
                              (b"crlf.rs", b"\r\n"), (b"main.rs", b"fn main(){}"), (b"x\xff.rs", b"\xff")],
        }
        for name, want in expected.items():
            with self.subTest(name=name):
                entries = decode_package(get_vector(name))["entries"]
                got = [(e["path"], e.get("content") if e["kind"] == 0 else e.get("target")) for e in entries]
                self.assertEqual(got, want)

    def test_negative_edits(self):
        original=get_vector("empty-rs-l2")
        edits=[]
        b=bytearray(original); b[8:10]=b"\x80\x00"; edits.append(("ULEB", b, "noncanonical ULEB"))
        b=bytearray(original); _,_,_,p=directory(b)[2]; b[p]^=1; edits.append(("offset",b,"section bounds"))
        b=bytearray(original); off,_,_,_=directory(b)[2]; b[off]^=1; edits.append(("section hash",b,"section hash"))
        b=bytearray(original); b[15]^=1; edits.append(("tree hash",b,"tree digest"))
        b=bytearray(original); off,_,_,_=directory(b)[5]; b[off+4:off+6]=b"\x9c\x02"; repair_section(b,5); edits.append(("sentinel",b,"CST tag or kind"))
        b=bytearray(original); off,_,_,_=directory(b)[5]; b[off+4:off+6]=b"\xd0\x02"; repair_section(b,5); edits.append(("unknown kind",b,"CST tag or kind"))
        b=bytearray(large_packet(1048576)); off,_,_,_=directory(b)[3]; b[off+36]=2; repair_section(b,3); edits.append(("chunk count",b,"blob chunk count"))
        for name,packet,message in edits:
            with self.subTest(name=name), self.assertRaisesRegex(FormatError,message): decode_package(packet)

if __name__ == "__main__": unittest.main()
