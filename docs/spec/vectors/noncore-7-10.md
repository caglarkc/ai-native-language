# DN-11 sections 7–10 record examples

Hand-chosen bytes below are section payloads, not full-packet goldens. They were chosen from v0.2 field definitions independently of the decoder; see `test_noncore_vectors.py` for durable positive and negative checks. All ULEBs are single-byte except SOURCE_FILE kind 269 (`8d 02`). The example FILE_TABLE ID 0 is a normal L2 file `Cargo.toml`, content `61`; pool ID 0 is UTF-8 `61`. CST preorder is `SOURCE_FILE` node → `FN` node → `IDENT` token; each node has one child and spans `[0,1)`.

| Section | Exact payload hex | Interpretation |
|---|---|---|
| CST 5 | `01 00 03 00 8d 02 01 00 66 01 01 76 00` | count=1; file=0; record count=3; node kind 269 child 1; node kind 102 child 1; token kind 118 string 0 |
| STRUCT_INDEX 7 | `02 06 00 00 00 01 02 00 06 00 01 00 01 0d 00` | two six-byte records: file 0, root ordinal 0 span 0–1 class 2 flags 0; file 0 child ordinal 1 span 0–1 class 13 flags 0 |
| PROJECT_MODEL 8 | `02 06 00 00 00 00 00 01 07 01 00 00 00 00 00 01` | package ID 0 and lib target ID 0, names/version S0, manifest/root F0, edition 2015 |
| MANIFEST 9 | `01 07 00 00 01 00 00 01 01` | F0, Cargo.toml, one dependency entry S0 span 0–1 |
| SYMBOL_TABLE 10 | `01 0c 00 00 00 00 00 01 02 01 00 00 00 00` | context 0, symbol 0, Crate, S0/S0, file optional 1 (F0), node optional 2 (ordinal 1), scope optional 1 (scope 0), remaining enums 0 |
| SCOPES 12 | `01 0a 00 00 00 00 00 01 00 01 00 00` | context 0, scope 0, no parent, F0 span 0–1, crate kind, member symbol 0, no shadows |

Record outer `01`/`02` is count, each next length byte frames the payload. Negative variants: remove class-2 record (orphan class-13), replace MANIFEST section with `00` or wrong kind, change symbol node optional `02` → `03` (points to token), or omit matching scope. These are isolated structural test records with symbol ID 0 only as field encoding, not a claim its semantic hash was independently recomputed. The semantic validity of an FN node as a macro expression is intentionally not asserted by these framing fixtures; full macro parsing remains outside these tests.
