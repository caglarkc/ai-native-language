"""Nested manifest full-packet independent fixture."""
import unittest
from prust_decoder import FormatError, decode_package
from test_vectors import get_vector, directory, repair_section

class NestedManifest(unittest.TestCase):
    def test_nested_and_wrong_kind(self):
        packet=get_vector("prep-nested-manifest")
        self.assertEqual([x["path"] for x in decode_package(packet)["entries"]],
            [b"member",b"member/.cargo",b"member/.cargo/config",b"member/.cargo/config.toml"])
        bad=bytearray(packet);off,_,_,_=directory(bad)[9];bad[off+3]=1;repair_section(bad,9)
        with self.assertRaisesRegex(FormatError,"manifest missing or kind mismatch"):decode_package(bad)
if __name__ == "__main__":unittest.main()
