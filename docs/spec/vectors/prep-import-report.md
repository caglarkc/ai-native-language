# IMPORT_REPORT manual record vectors

Each positive and negative byte sequence is an entire section payload. Bytes [0,1) are record count `01`; [1,2) record payload length; [2,3) is tag; remaining bytes [3,end) are fields shown below (all ULEB unless stated). No decoder/foreign output was used to choose bytes. Test entries: F0 path `A`, F1 path `a` are normal L2 files with content `61`; F2 `x.rs` is empty L0. STRING_POOL S0=`tool`. Unknown-kind set is specified only for tag 6.

| Tag | Fields / precise payload extent | Positive hex | Negative hex → expected error |
|---:|---|---|---|
| 0 | downgrade: F=0, from=2, to=1, reason=1, optional offset absent; record bytes [2,8) | `01 06 00 00 02 01 01 00` | `01 06 00 00 01 02 01 00` → `downgrade report` |
| 1 | special-file: path length=1, path=78, FIFO kind=0; record bytes [2,6) | `01 04 01 01 78 00` | `01 04 01 01 78 03` → `special file report` |
| 2 | unresolved-count: reason=0, count=1; record bytes [2,5) | `01 03 02 00 01` | `01 03 02 0a 01` → `report reason` |
| 3 | tool-version: tool S0, version S0; record bytes [2,5) | `01 03 03 00 00` | `01 03 03 01 00` → `string reference` |
| 4 | ascii-collision: first F0=A, second F1=a; record bytes [2,5) | `01 03 04 00 01` | `01 03 04 01 00` → `case collision report` |
| 5 | l0-rust: F2=x.rs L0, reason L1orL0File=7, sema enabled; record bytes [2,5) | `01 03 05 02 07` | `01 03 05 02 08` → `L0 report` |
| 6 | unknown-kind: F0, level=2, node=0, ordinal=0, matching unknown set; record bytes [2,7) | `01 05 06 00 02 00 00` | `01 05 06 00 02 00 01` → `unknown kind report` |

Origin: original synthetic examples authored for this repository from approved v0.2; no external fixture. Repository contribution license applies, no separate license grant is asserted. Both JSON and test are source text, not cross-engine proof. Full-packet forms, STRUCT_INDEX class fixtures and T1 are not covered by this batch.

JSON file-byte SHA-256: `2001e347e37fae354bfcb93cc6e8da0f3c0a1c3bd8f5ccbc69cb52efd057c200`.
Test source-byte SHA-256: `984ceb4eef63e5be1b74a1ace0143391244158e608e77a8db6fa13ff4d224ed7`.
