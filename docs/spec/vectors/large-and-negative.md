# Large blobs and malformed packets

The expected values below were independently calculated from fixed byte choices and Python standard-library SHA-256, before consulting the decoder. `test_vectors.py` reconstructs the packets from the exact recipes; no large data file is checked in. They are not cross-engine T1 results.

For each case: the single file is raw path `large.bin`, type file, mode 0, L0, edition 0, blob ID 0, content byte `78` repeated N times. Blob store: count 1, SHA-256(content), ULEB(N), chunk count, then for each chunk SHA-256(chunk), ULEB(length), repeated `78` bytes. Chunks are 1,048,576 and optionally 1 byte. STRING_POOL/CST/TOKENS/sections 7–12/14 all contain `00`; 13 absent. Header and context match the core examples. Directory contains kinds 2–12, 14 sorted, critical=1, contiguous offsets and SHA-256 of each payload.

| N | chunks | content SHA-256 | tree SHA-256 | packet bytes | packet SHA-256 |
|---|---|---|---|---:|---|
| 1048576 | 1048576 | `8f990ba0b577b51cf009ea049368c16bbda1b21e1b93be07a824758bb253c39b` | `7b91d3f6fb3680512805d77e049351693c0d6b0506111479b7f32a5c1f16cb5c` | 1049240 | `cca0462980cad0d75fa6a06c385724999ccec4359083a035e5a6acc59742fa3c` |
| 1048577 | 1048576, 1 | `154b8ed3c2383ce429058768595935faf7851b5c38db2b1732594be1d88bc05a` | `1c2a147f6f4edb610c4d143e3aa1da94389143be902ccdcda813b0faf3bb22c7` | 1049274 | `ba8e88a50b37949de16b294f6d3b0dc6770a72ed56709c88d6a64253c15a42f6` |

First chunk SHA-256 is `8f990ba0b577b51cf009ea049368c16bbda1b21e1b93be07a824758bb253c39b`; second chunk `78` SHA-256 is `2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881`. Section 3 starts at offset 535; lengths 1048648 and 1048682. Section 4 starts 1049183 and 1049217, respectively; length 48. Section 2 begins 534; sections 5–12 and 14 each occupy one byte after section 4.

## Frozen byte-edit negative recipes

All edits below copy `empty-rs-l2.hex` unless noted. The assertions require the named rejection, not merely any failure:

- ULEB: bytes [8,10) `00 02` → `80 00`; reject noncanonical major.
- Offset: XOR 1 into the first byte of section 2 directory offset; reject section bounds.
- Section SHA: XOR 1 into section 2 payload byte; reject section hash.
- Tree SHA: XOR 1 into byte 15 in header; reject tree digest.
- Sentinel: in section 5, replace SOURCE_FILE bytes at payload offsets 4–5 `8d 02` → TOMBSTONE `9c 02`; recompute only section 5 SHA in directory; reject CST kind.
- Unknown kind: change the same section 5 kind bytes `8d 02` to `d0 02` (336), repair the section SHA; reject unsupported kind.
- Chunk count: reconstruct 1048576 recipe, set section 3 byte at payload offset 36 from `01` to `02`; recompute only section 3 SHA in directory; reject blob chunk count.

The independent `directory` helper walks only framing to find the exact field positions; it does not call the decoder. Section hashes are repaired with stdlib SHA-256 to reach the intended deeper check.
