# Nested manifest full packet

Original synthetic directory entries and section payloads manually chosen from v0.2, independent of decoder output or foreign fixtures. `member` and `member/.cargo` are directories; F2 and F3 are empty L0 files. Both names are separate captured files; no claim about Cargo effective precedence.

Tree preimage `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 04 06 6d 65 6d 62 65 72 01 00 0d 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 01 00 14 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 2f 63 6f 6e 66 69 67 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55 19 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 2f 63 6f 6e 66 69 67 2e 74 6f 6d 6c 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55`; digest `1b2b07b73fb54d91415ba067d2ffb2992e3012737f7679591aa3edcc051292ad`; packet 723 bytes; packet SHA-256 `79055558492693113fb9e862d457a22705698caa6822a0dec946a1e290f70e4f`. Header [0,78); directory [78,523).

| File ID | raw path | type | manifest kind |
|---:|---|---|---:|
| 0 | `member` | directory | — |
| 1 | `member/.cargo` | directory | — |
| 2 | `member/.cargo/config` | empty L0 file | 2 |
| 3 | `member/.cargo/config.toml` | empty L0 file | 2 |

Section 9 `02 03 02 02 00 03 03 02 00`: two framed records, F2 and F3, kind 2, empty entry lists. Negative: section 9 payload byte 3 changes kind 2→1; recompute section 9 directory SHA; expected `manifest missing or kind mismatch`.

Directory and payload byte ranges:
- Section 2: directory `02 01 8b 04 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [523,524) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 3: directory `03 01 8c 04 23 d5 3e e9 d8 68 f1 72 74 29 c0 87 fe 62 ea fb 5a c9 38 2f e5 6b 2d 71 bd 91 26 30 d4 2f e0 63 fb`; payload [524,559) `01 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55 00 00`; SHA-256 `d53ee9d868f1727429c087fe62eafb5ac9382fe56b2d71bd912630d42fe063fb`.
- Section 4: directory `04 01 af 04 93 01 46 c4 ed 32 c9 b7 f4 20 2a df ce a6 95 ee b1 d0 1b 4f ac 7b 48 21 45 58 eb c9 60 a1 7e 32 5c fc`; payload [559,706) `04 06 6d 65 6d 62 65 72 01 00 0d 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 01 00 14 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 2f 63 6f 6e 66 69 67 00 00 00 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55 19 6d 65 6d 62 65 72 2f 2e 63 61 72 67 6f 2f 63 6f 6e 66 69 67 2e 74 6f 6d 6c 00 00 00 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55`; SHA-256 `46c4ed32c9b7f4202adfcea695eeb1d01b4fac7b48214558ebc960a17e325cfc`.
- Section 5: directory `05 01 c2 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [706,707) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 6: directory `06 01 c3 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [707,708) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 7: directory `07 01 c4 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [708,709) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 8: directory `08 01 c5 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [709,710) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 9: directory `09 01 c6 05 09 47 e4 ef 48 4a 43 39 d5 53 3a db 90 d3 95 13 0d 7d 2d c3 96 75 7f cd 96 45 d9 c1 82 f5 3f 7b 20`; payload [710,719) `02 03 02 02 00 03 03 02 00`; SHA-256 `47e4ef484a4339d5533adb90d395130d7d2dc396757fcd9645d9c182f53f7b20`.
- Section 10: directory `0a 01 cf 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [719,720) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 11: directory `0b 01 d0 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [720,721) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 12: directory `0c 01 d1 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [721,722) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
- Section 14: directory `0e 01 d2 05 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`; payload [722,723) `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.

Hex Git-file SHA-256 `b4861bb317da1a8eaaae0b29ef4afd8aab8cdcb81bac074f98b59367d90d9414`; test Git-file SHA-256 `9044dbe02c6bb7b7479dab315f3084f35d607e9cd78d51801782067c3b76ec54`. Original synthetic contribution, repository license applies; no separate license grant. Scope is these nested paths, not T1 or full §7.5 coverage.
