"""Hand-selected cache records and malformed framing."""
import json
from pathlib import Path
import unittest
from prust_decoder import FormatError, validate_cache
ROOT=Path(__file__).resolve().parents[2]
def fixture():return json.loads((ROOT / "docs/spec/vectors/prep-semantic-cache.json").read_text())
class CacheProfile(unittest.TestCase):
    def test_four_tags_and_unknown_version(self):
        f=fixture();entries=[{"kind":0,"level":0,"path":b"a.rs","content":b"a"}]
        args=(entries,[b"a",b"b",b"c",b"d"],[0])
        validate_cache(bytes.fromhex(f["valid_v1_hex"]),*args)
        validate_cache(bytes.fromhex(f["unknown_version_hex"]),*args)
        for key,error in [("duplicate_hex","record order"),("bad_string_hex","string reference"),
                          ("bad_context_hex","context reference"),("bad_length_hex","truncated"),
                          ("bad_version_hex","noncanonical ULEB")]:
            with self.subTest(key=key),self.assertRaisesRegex(FormatError,error):
                validate_cache(bytes.fromhex(f[key]),*args)
if __name__ == "__main__":unittest.main()
