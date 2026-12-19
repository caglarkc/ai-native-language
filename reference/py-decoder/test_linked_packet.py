"""Check frozen independent linked packet and finite deep CST."""
import hashlib
import unittest
from prust_decoder import FormatError, decode_package, _read_chunks
from test_vectors import get_vector, directory, repair_section, u

class LinkedPacketTests(unittest.TestCase):
    def test_linked_tree(self):
        packet=get_vector("linked-noncore")
        result=decode_package(packet)
        self.assertEqual([(e["path"],e["content"]) for e in result["entries"]], [(b"a.rs",b"a")])

    def test_linked_reference_mutations(self):
        original=get_vector("linked-noncore")
        edits=[]
        b=bytearray(original);off,_,_,_=directory(b)[11];b[off+8]=1;repair_section(b,11)
        edits.append((b,"occurrence binding"))
        b=bytearray(original);off,_,_,_=directory(b)[12];b[off+10]=1;repair_section(b,12)
        edits.append((b,"scope membership"))
        for data,message in edits:
            with self.subTest(message=message), self.assertRaisesRegex(FormatError,message):
                decode_package(data)

    def test_deep_iterative_and_limit(self):
        depth=2048
        # One SOURCE_FILE root, 2047 FN nodes, one IDENT token.
        node=b"\x00\x66\x01"
        payload=b"\x01\x00"+u(depth+1)+b"\x00\x8d\x02\x01"+node*(depth-1)+b"\x01\x76\x00"
        entry={"kind":0,"level":2,"content_hash":hashlib.sha256(b"a").digest()}
        self.assertEqual(_read_chunks(payload,[b"a"],[entry],2),{0:b"a"})
        with self.assertRaisesRegex(FormatError,"record limit"):
            _read_chunks(payload,[b"a"],[entry],2,max_records=1000)

if __name__ == "__main__": unittest.main()
