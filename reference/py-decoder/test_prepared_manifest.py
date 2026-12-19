"""Frozen full-package manifest coverage and exact negative variants."""
import unittest
from prust_decoder import FormatError, decode_package
from test_vectors import get_vector, directory, sha, u, field

def edit_manifest(packet, missing):
    parts={k:packet[o:o+n] for k,(o,n,_,_) in directory(packet).items()}
    section=bytearray(parts[9])
    if missing:
        section=bytearray(bytes([5])+section[5:]) # remove F1 config record
    else:
        section[3]=1 # F1 config kind 2 -> Cargo.lock kind 1
    parts[9]=bytes(section)
    prefix=(b"PRUST02\0\0\x02"+field(b"1")+field(b"1")+b"\x01"+packet[15:47]
            +b"\0\x01"+field(b"x86_64-unknown-linux-gnu")+b"\0\0\0"+u(len(parts)))
    start=0
    while True:
        offset=start;d=b""
        for kind,value in sorted(parts.items()):
            d+=u(kind)+b"\x01"+u(offset)+u(len(value))+sha(value);offset+=len(value)
        nxt=len(prefix)+len(d)
        if nxt==start:break
        start=nxt
    return prefix+d+b"".join(parts[k] for k in sorted(parts))

class ManifestPacketTests(unittest.TestCase):
    def test_complete_and_typed_negative(self):
        packet=get_vector("prep-manifest-family")
        names=[b".cargo",b".cargo/config",b".cargo/config.toml",b"Cargo.lock",b"Cargo.toml",b"rust-toolchain",b"rust-toolchain.toml"]
        self.assertEqual([x["path"] for x in decode_package(packet)["entries"]],names)
        for missing in (True,False):
            with self.subTest(missing=missing),self.assertRaisesRegex(FormatError,"manifest missing or kind mismatch"):
                decode_package(edit_manifest(packet,missing))
if __name__ == "__main__":unittest.main()
