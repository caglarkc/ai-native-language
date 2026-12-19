"""Resource caps and excluded path boundary regression tests."""
import hashlib
import unittest
from prust_decoder import FormatError, decode_package, _read_chunks, read_blob_store
from test_vectors import get_vector, directory, sha, u, field

def exclude_from_frozen(name, exclusion):
    original=get_vector(name)
    sections={k:original[o:o+n] for k,(o,n,_,_) in directory(original).items()}
    prefix=(b"PRUST02\0\0\x02"+field(b"1")+field(b"1")+b"\x01"+original[15:47]
            +b"\x01"+field(exclusion)+b"\x01"+field(b"x86_64-unknown-linux-gnu")
            +b"\0\0\0"+u(len(sections)))
    start=0
    while True:
        off=start;d=b""
        for kind,value in sorted(sections.items()):
            d+=u(kind)+b"\x01"+u(off)+u(len(value))+sha(value);off+=len(value)
        n=len(prefix)+len(d)
        if n==start:break
        start=n
    return prefix+d+b"".join(sections[k] for k in sorted(sections))

class LimitsTests(unittest.TestCase):
    def test_aggregate_blob_store_limit(self):
        blobs = sorted((b"abc", b"def"), key=lambda b:(hashlib.sha256(b).digest(), b))
        # Independent literal content and standard SHA; each is one 3-byte chunk.
        payload = b"\x02" + b"".join(hashlib.sha256(b).digest() + b"\x03\x01" +
            hashlib.sha256(b).digest() + b"\x03" + b for b in blobs)
        with self.assertRaisesRegex(FormatError,"blob resource limit"):
            read_blob_store(payload,max_blob_bytes=3)
        self.assertEqual(read_blob_store(payload,max_blob_bytes=6), blobs)

    def test_repeated_token_limit_before_join(self):
        entry={"kind":0,"level":1,"content_hash":hashlib.sha256(b"aaa").digest()}
        payload=bytes.fromhex("01 00 03 76 00 76 00 76 00")
        with self.assertRaisesRegex(FormatError,"output resource limit"):
            _read_chunks(payload,[b"a"],[entry],1,output_budget=[2])
        self.assertEqual(_read_chunks(payload,[b"a"],[entry],1,output_budget=[3]),{0:b"aaa"})

    def test_combined_files_and_l0(self):
        packet=get_vector("mixed-core-l1")
        with self.assertRaisesRegex(FormatError,"output resource limit"):
            decode_package(packet,max_output_bytes=22)
        self.assertEqual(len(decode_package(packet,max_output_bytes=23)["entries"]),5)

    def test_exclusion_component_boundary_with_valid_hashes(self):
        for name in (b"d", b"d/a"):
            with self.subTest(name=name), self.assertRaisesRegex(FormatError,"excluded path present"):
                decode_package(exclude_from_frozen("raw-dir-symlink",name))
        for name in (b"dx",b"d2"):
            with self.subTest(name=name):
                self.assertEqual(len(decode_package(exclude_from_frozen("raw-dir-symlink",name))["entries"]),3)

if __name__ == "__main__": unittest.main()
