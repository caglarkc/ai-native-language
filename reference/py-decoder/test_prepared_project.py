"""Frozen multi-file project packet and targeted cross-reference negatives."""
import unittest
from prust_decoder import FormatError, decode_package
from test_vectors import get_vector, directory, repair_section

class PreparedProject(unittest.TestCase):
    def test_tree_and_negative_refs(self):
        packet=get_vector("prep-multiproject")
        self.assertEqual([(e["path"],e["content"]) for e in decode_package(packet)["entries"]],
                         [(b"Cargo.toml",b"a"),(b"src.rs",b"a")])
        b=bytearray(packet);off,_,_,_=directory(b)[11];b[off+8]=1;repair_section(b,11)
        with self.assertRaisesRegex(FormatError,"occurrence binding"):decode_package(b)
        b=bytearray(packet);off,size,_,_=directory(b)[8];b[off+size-2]=3;repair_section(b,8)
        with self.assertRaisesRegex(FormatError,"file reference"):decode_package(b)

if __name__ == "__main__": unittest.main()
