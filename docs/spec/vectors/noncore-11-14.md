# DN-11 sections 11–14 record vectors

Hand-chosen section payloads, not full-package goldens. Record count and byte lengths lead every listed payload. The test files and contexts are explicit in `test_semantic_vectors.py`. No implementation output or Rust fixture supplied expected values.

| Feature | Exact payload hex / fixture |
|---|---|
| OCCURRENCES bound | `01 09 00 00 00 00 01 00 00 01 00` — context F token start/end tag/binding role flags |
| OCCURRENCES unresolved | `01 09 00 00 00 00 01 01 00 10 01`; tests bad reference and bad span |
| SCOPES | `02 0a 00 00 00 00 00 01 00 01 00 00 0a 00 01 01 01 00 01 03 01 01 00`: root F0 and child F1; negatives reverse root order and self-parent |
| CACHE | version 1, four framed records tag 0–3: `01 04 06 00 00 00 00 01 00 06 00 01 00 00 01 00 06 00 02 00 00 01 00 06 00 03 00 00 01 00`; unknown version `02 ff ff` is skipped |
| IMPORT_REPORT | `07 06 00 00 02 01 01 00 04 01 01 78 00 03 02 00 01 03 03 00 00 03 04 00 01 03 05 02 07 05 06 00 02 00 00`: all tags 0–6; tests missing L0/unknown, sema-off L0 and wrong unknown target |

Scope IDs and members are isolated structural examples, not independently recomputed semantic symbol IDs. Expression validity for macro arguments is a source-analyzer concern beyond this decoder's structural ancestry/span checks.
