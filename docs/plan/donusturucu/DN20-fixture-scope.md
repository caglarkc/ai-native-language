# DN-20 ordinary L2 fixture scope

The explicit allowlist pins 164 independently authored DN-23 cases at `296636e47c6a557f1afaf2a926b5db9ceae46f6b`. Source is data only: the harness does not compile or execute fixture source. Every expected byte sequence is independently specified; 37 include a stored source SHA-256, while for 127 the hash is calculated from the independently specified expected bytes. The driver reports each case and totals even on failure.

| Category | Selected | Catalog total |
| --- | ---: | ---: |
| bytes | 15 | 28 |
| comments | 22 | 24 |
| editions | 15 | 24 |
| expressions | 0 | 2 |
| items | 45 | 52 |
| literals | 43 | 43 |
| unicode | 24 | 24 |
| macros, malformed, opaque, project, semantic, size | 0 | 209 |
| Total | 164 | 406 |

Selection requires hand-expected L2 bytes, parse-valid metadata, no expected opacity, one inline regular source file and consistent edition. The two expressions cases have contradictory edition metadata. The remaining 242 are outside this run, including expected errors, opaque and non-syntax categories; they are not all necessarily required syntax cases. DN-20 and T2 remain open pending full acceptance. Earlier 11/11 evidence at `da8dc7e2543d148cd4a2c0d71669bfb34ed24831`, Ubuntu run 50428008750 and Rust run 50428008782, remains separate.

Published project capture evidence is separate: #114 at `c0da1e4d8ff5f9cf7b224085cdc39a3e8df52ee1`, run 50426813577 reported 58 pass, zero fail and zero unsupported with fixture pin above and independent Python `ced40939579f083a1f7def92be8b0460f87ab47f`; Rust run 50426813500 passed Ubuntu and macOS. This does not close DN-30 or T9.

Design dependencies: DN-21 (L1 and reason/report) and DN-22 (STRUCT_INDEX and opacity) depend on DN-20. DN-31 (PROJECT_MODEL/MANIFEST, workspace editions and links) depends on DN-20 and DN-30; DN-32 (verified atomic export) on DN-21 and DN-30; DN-33 (CLI and T9 with separate input/output Cargo assertions) on DN-31, DN-32 and DN-22.
