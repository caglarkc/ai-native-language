# Mixed L1 and raw path packet

Manually chosen records and token kind/string IDs below; no decoder or Rust output was used to choose bytes. Python standard library computed SHA-256, ULEB values and offsets. This is a frozen example, not a T1 result. Ranges are zero-based and half-open.

Header fields match README.md. File table entries in byte-path order:

- ID 0: path `62 6f 6d 2e 72 73`, content `ef bb bf`, SHA-256 `f1945cd6c19e56b3c1c78943ef5ec18116907a4ca1efc40a57d48ab1db7adfc5`, level 1, edition 0, mode 0, ref 0; L1 `(kind,string_id)` [(335, 10)].
- ID 1: path `63 6f 6d 6d 65 6e 74 2e 72 73`, content `2f 2f 20 68 69 0a`, SHA-256 `e27531d6687298ea25339510c38bc52de8fd0899f836d9393318b5d9ace21163`, level 1, edition 0, mode 0, ref 0; L1 `(kind,string_id)` [(63, 5), (327, 0)].
- ID 2: path `63 72 6c 66 2e 72 73`, content `0d 0a`, SHA-256 `7eb70257593da06f682a3ddda54a9d260d4fc514f645237f5ca74b08f8da61a6`, level 1, edition 0, mode 0, ref 0; L1 `(kind,string_id)` [(327, 1)].
- ID 3: path `6d 61 69 6e 2e 72 73`, content `66 6e 20 6d 61 69 6e 28 29 7b 7d`, SHA-256 `31e5dcd37dc8ea480e4b39c30682a12fcb22b5bce61d46ea10b3d7ae92e3ed0e`, level 1, edition 0, mode 0, ref 0; L1 `(kind,string_id)` [(103, 6), (327, 2), (118, 7), (157, 3), (254, 4), (156, 8), (253, 9)].
- ID 4: path `78 ff 2e 72 73`, content `ff`, SHA-256 `a8100ae6aa1940d0b663bb31cd466142ebbdbd5187131b92d93818987832eb89`, level 0, edition 0, mode 0, ref 0; L0 blob 0.

STRING_POOL IDs, byte values (UTF-8):
- 0: `0a`
- 1: `0d 0a`
- 2: `20`
- 3: `28`
- 4: `29`
- 5: `2f 2f 20 68 69`
- 6: `66 6e`
- 7: `6d 61 69 6e`
- 8: `7b`
- 9: `7d`
- 10: `ef bb bf`

Tree preimage `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 05 06 62 6f 6d 2e 72 73 00 00 f1 94 5c d6 c1 9e 56 b3 c1 c7 89 43 ef 5e c1 81 16 90 7a 4c a1 ef c4 0a 57 d4 8a b1 db 7a df c5 0a 63 6f 6d 6d 65 6e 74 2e 72 73 00 00 e2 75 31 d6 68 72 98 ea 25 33 95 10 c3 8b c5 2d e8 fd 08 99 f8 36 d9 39 33 18 b5 d9 ac e2 11 63 07 63 72 6c 66 2e 72 73 00 00 7e b7 02 57 59 3d a0 6f 68 2a 3d dd a5 4a 9d 26 0d 4f c5 14 f6 45 23 7f 5c a7 4b 08 f8 da 61 a6 07 6d 61 69 6e 2e 72 73 00 00 31 e5 dc d3 7d c8 ea 48 0e 4b 39 c3 06 82 a1 2f cb 22 b5 bc e6 1d 46 ea 10 b3 d7 ae 92 e3 ed 0e 05 78 ff 2e 72 73 00 00 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89`.
Tree SHA-256 `0b36905c869ff9fd30661a03b14c576f154eeffb45ec03eb44d9370987cccaab`.
Header `[0,78)`; magic [0,8), version [8,10), rustc [10,12), ra [12,14), kind [14,15), tree digest [15,47), exclusions/context/count [47,78).

Directory entries:
- section 2: entry [78,115) `02 01 8b 04 22 35 51 87 43 eb c3 2d 60 e6 09 63 f6 64 a9 a6 7c aa 0e 22 78 06 cb 05 af de ee 5f 56 56 1f 37 c9` = kind, flags=1, offset 523, length 34, SHA-256 `35518743ebc32d60e60963f664a9a67caa0e227806cb05afdeee5f56561f37c9`; payload [523,557) `0b 01 0a 02 0d 0a 01 20 01 28 01 29 05 2f 2f 20 68 69 02 66 6e 04 6d 61 69 6e 01 7b 01 7d 03 ef bb bf`.
- section 3: entry [115,152) `03 01 ad 04 45 1f ff 59 1b bc 16 78 ad e7 e2 28 16 cd 49 f3 2d 2c e6 89 5c 1d 3b 21 3e 8e b1 ce 70 b7 53 48 b9` = kind, flags=1, offset 557, length 69, SHA-256 `1fff591bbc1678ade7e22816cd49f32d2ce6895c1d3b213e8eb1ce70b75348b9`; payload [557,626) `01 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 01 01 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 01 ff`.
- section 4: entry [152,190) `04 01 f2 04 e2 01 d2 a9 64 e0 ec c6 cb f4 86 7f aa 38 b8 ca d3 9b 6c dd d2 f7 15 a3 61 c4 69 13 29 b2 33 28 75 b9` = kind, flags=1, offset 626, length 226, SHA-256 `d2a964e0ecc6cbf4867faa38b8cad39b6cddd2f715a361c4691329b2332875b9`; payload [626,852) `05 06 62 6f 6d 2e 72 73 00 00 01 00 00 f1 94 5c d6 c1 9e 56 b3 c1 c7 89 43 ef 5e c1 81 16 90 7a 4c a1 ef c4 0a 57 d4 8a b1 db 7a df c5 0a 63 6f 6d 6d 65 6e 74 2e 72 73 00 00 01 00 00 e2 75 31 d6 68 72 98 ea 25 33 95 10 c3 8b c5 2d e8 fd 08 99 f8 36 d9 39 33 18 b5 d9 ac e2 11 63 07 63 72 6c 66 2e 72 73 00 00 01 00 00 7e b7 02 57 59 3d a0 6f 68 2a 3d dd a5 4a 9d 26 0d 4f c5 14 f6 45 23 7f 5c a7 4b 08 f8 da 61 a6 07 6d 61 69 6e 2e 72 73 00 00 01 00 00 31 e5 dc d3 7d c8 ea 48 0e 4b 39 c3 06 82 a1 2f cb 22 b5 bc e6 1d 46 ea 10 b3 d7 ae 92 e3 ed 0e 05 78 ff 2e 72 73 00 00 00 00 00 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89`.
- section 5: entry [190,227) `05 01 d4 06 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 852, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [852,853) `00`.
- section 6: entry [227,264) `06 01 d5 06 27 c2 ec ad 09 d6 3c c2 b3 8c c3 56 8d 39 64 e3 09 9a b5 32 89 45 bd 58 66 98 67 4c 02 d3 7e 45 f5` = kind, flags=1, offset 853, length 39, SHA-256 `c2ecad09d63cc2b38cc3568d3964e3099ab5328945bd586698674c02d37e45f5`; payload [853,892) `04 00 01 cf 02 0a 01 02 3f 05 c7 02 00 02 01 c7 02 01 03 07 67 06 c7 02 02 76 07 9d 01 03 fe 01 04 9c 01 08 fd 01 09`.
- section 7: entry [264,301) `07 01 fc 06 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 892, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [892,893) `00`.
- section 8: entry [301,338) `08 01 fd 06 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 893, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [893,894) `00`.
- section 9: entry [338,375) `09 01 fe 06 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 894, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [894,895) `00`.
- section 10: entry [375,412) `0a 01 ff 06 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 895, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [895,896) `00`.
- section 11: entry [412,449) `0b 01 80 07 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 896, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [896,897) `00`.
- section 12: entry [449,486) `0c 01 81 07 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 897, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [897,898) `00`.
- section 14: entry [486,523) `0e 01 82 07 01 6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d` = kind, flags=1, offset 898, length 1, SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`; payload [898,899) `00`.

Full packet: [mixed-core-l1.hex](mixed-core-l1.hex); 899 bytes.
