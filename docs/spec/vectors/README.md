# DN-11 independent packet examples

Manually specified section records and field choices, independent of the decoder and Rust. Python stdlib performs SHA-256 and ULEB/directory arithmetic. Review examples only, not a T1 result. Offsets are zero-based and half-open. Header: rustc and RA texts 1, kind version 1; no exclusions; one x86_64-unknown-linux-gnu context with zero flags/features/cfg; section 13 absent.

## empty-project

Empty FILE_TABLE and required sections.

- Tree preimage `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 00`.
- Tree SHA-256 `870b8d5acf19c4c20441d4d061f3eaa5f97efb5ec0c136bd7619a13ace9ebeaf`.
- Header prefix `[0,78)`: magic [0,8), version [8,10), rustc [10,12), ra [12,14), kind [14,15), digest [15,47), exclusions/context/count [47,78).
- Directory `[78,522)`: each entry is kind, flags=1, absolute offset, length, SHA-256.
- Payload offsets, bytes and digest:
  - Section 2 `[522,523)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 3 `[523,524)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 4 `[524,525)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 5 `[525,526)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 6 `[526,527)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 7 `[527,528)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 8 `[528,529)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 9 `[529,530)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 10 `[530,531)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 11 `[531,532)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 12 `[532,533)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 14 `[533,534)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.

- Full packet [empty-project.hex](empty-project.hex), 534 bytes.

## empty-rs-l2

Path e.rs: L2, SOURCE_FILE 269, zero children, empty content.

- Tree preimage `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 01 04 65 2e 72 73 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55`.
- Tree SHA-256 `c75f383e3ef2026a843dcc3a65f123a55601d87f6ed4954cad2ab9c9f3d3dc0e`.
- Header prefix `[0,78)`: magic [0,8), version [8,10), rustc [10,12), ra [12,14), kind [14,15), digest [15,47), exclusions/context/count [47,78).
- Directory `[78,522)`: each entry is kind, flags=1, absolute offset, length, SHA-256.
- Payload offsets, bytes and digest:
  - Section 2 `[522,523)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 3 `[523,524)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 4 `[524,567)`: `01 04 65 2e 72 73 00 00 02 00 00 e3 b0 c4 42 98 fc 1c 14 9a fb f4 c8 99 6f b9 24 27 ae 41 e4 64 9b 93 4c a4 95 99 1b 78 52 b8 55`; SHA-256 `6f4e577723618c80343f19a41862d3a261973d5d416fa8f48be76e73bf1ebbf4`.
  - Section 5 `[567,574)`: `01 00 01 00 8d 02 00`; SHA-256 `4c089bd92c2421ab4d7e8db49491fb47e8ee758795470e3545438280c8072e0f`.
  - Section 6 `[574,575)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 7 `[575,576)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 8 `[576,577)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 9 `[577,578)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 10 `[578,579)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 11 `[579,580)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 12 `[580,581)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 14 `[581,582)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.

- Full packet [empty-rs-l2.hex](empty-rs-l2.hex), 582 bytes.

## raw-dir-symlink

Directory d; file d/a L0 with ff blob 0; symlink d/l to ../a; mode 0.

- Tree preimage `50 52 55 53 54 2d 54 52 45 45 2d 30 32 00 03 01 64 01 00 03 64 2f 61 00 00 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 03 64 2f 6c 02 00 04 2e 2e 2f 61`.
- Tree SHA-256 `c953a8de9cb442a1e3bf511dc0ac86dc04ceea7217863ba6bbfd187595217e82`.
- Header prefix `[0,78)`: magic [0,8), version [8,10), rustc [10,12), ra [12,14), kind [14,15), digest [15,47), exclusions/context/count [47,78).
- Directory `[78,522)`: each entry is kind, flags=1, absolute offset, length, SHA-256.
- Payload offsets, bytes and digest:
  - Section 2 `[522,523)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 3 `[523,592)`: `01 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 01 01 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 01 ff`; SHA-256 `1fff591bbc1678ade7e22816cd49f32d2ce6895c1d3b213e8eb1ce70b75348b9`.
  - Section 4 `[592,649)`: `03 01 64 01 00 03 64 2f 61 00 00 00 00 00 a8 10 0a e6 aa 19 40 d0 b6 63 bb 31 cd 46 61 42 eb bd bd 51 87 13 1b 92 d9 38 18 98 78 32 eb 89 03 64 2f 6c 02 00 04 2e 2e 2f 61`; SHA-256 `fa81002d00f1e9eee2b9d45eeeb42718529399d439c22ec58e7caa97ca905d39`.
  - Section 5 `[649,650)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 6 `[650,651)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 7 `[651,652)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 8 `[652,653)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 9 `[653,654)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 10 `[654,655)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 11 `[655,656)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 12 `[656,657)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.
  - Section 14 `[657,658)`: `00`; SHA-256 `6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d`.

- Full packet [raw-dir-symlink.hex](raw-dir-symlink.hex), 658 bytes.


## Directory entry byte ranges

Each line spells out the frozen directory entry fields as `[start,end)`; ULEB fields use their exact bytes.

### empty-project

- kind [78,79) `02` = 2; flags [79,80) `01` = 1; offset [80,82) `8a 04` = 522; length [82,83) `01` = 1; SHA-256 [83,115) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [115,116) `03` = 3; flags [116,117) `01` = 1; offset [117,119) `8b 04` = 523; length [119,120) `01` = 1; SHA-256 [120,152) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [152,153) `04` = 4; flags [153,154) `01` = 1; offset [154,156) `8c 04` = 524; length [156,157) `01` = 1; SHA-256 [157,189) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [189,190) `05` = 5; flags [190,191) `01` = 1; offset [191,193) `8d 04` = 525; length [193,194) `01` = 1; SHA-256 [194,226) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [226,227) `06` = 6; flags [227,228) `01` = 1; offset [228,230) `8e 04` = 526; length [230,231) `01` = 1; SHA-256 [231,263) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [263,264) `07` = 7; flags [264,265) `01` = 1; offset [265,267) `8f 04` = 527; length [267,268) `01` = 1; SHA-256 [268,300) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [300,301) `08` = 8; flags [301,302) `01` = 1; offset [302,304) `90 04` = 528; length [304,305) `01` = 1; SHA-256 [305,337) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [337,338) `09` = 9; flags [338,339) `01` = 1; offset [339,341) `91 04` = 529; length [341,342) `01` = 1; SHA-256 [342,374) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [374,375) `0a` = 10; flags [375,376) `01` = 1; offset [376,378) `92 04` = 530; length [378,379) `01` = 1; SHA-256 [379,411) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [411,412) `0b` = 11; flags [412,413) `01` = 1; offset [413,415) `93 04` = 531; length [415,416) `01` = 1; SHA-256 [416,448) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [448,449) `0c` = 12; flags [449,450) `01` = 1; offset [450,452) `94 04` = 532; length [452,453) `01` = 1; SHA-256 [453,485) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [485,486) `0e` = 14; flags [486,487) `01` = 1; offset [487,489) `95 04` = 533; length [489,490) `01` = 1; SHA-256 [490,522) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.

### empty-rs-l2

- kind [78,79) `02` = 2; flags [79,80) `01` = 1; offset [80,82) `8a 04` = 522; length [82,83) `01` = 1; SHA-256 [83,115) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [115,116) `03` = 3; flags [116,117) `01` = 1; offset [117,119) `8b 04` = 523; length [119,120) `01` = 1; SHA-256 [120,152) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [152,153) `04` = 4; flags [153,154) `01` = 1; offset [154,156) `8c 04` = 524; length [156,157) `2b` = 43; SHA-256 [157,189) `6f 4e 57 77 23 61 8c 80 34 3f 19 a4 18 62 d3 a2 61 97 3d 5d 41 6f a8 f4 8b e7 6e 73 bf 1e bb f4`.
- kind [189,190) `05` = 5; flags [190,191) `01` = 1; offset [191,193) `b7 04` = 567; length [193,194) `07` = 7; SHA-256 [194,226) `4c 08 9b d9 2c 24 21 ab 4d 7e 8d b4 94 91 fb 47 e8 ee 75 87 95 47 0e 35 45 43 82 80 c8 07 2e 0f`.
- kind [226,227) `06` = 6; flags [227,228) `01` = 1; offset [228,230) `be 04` = 574; length [230,231) `01` = 1; SHA-256 [231,263) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [263,264) `07` = 7; flags [264,265) `01` = 1; offset [265,267) `bf 04` = 575; length [267,268) `01` = 1; SHA-256 [268,300) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [300,301) `08` = 8; flags [301,302) `01` = 1; offset [302,304) `c0 04` = 576; length [304,305) `01` = 1; SHA-256 [305,337) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [337,338) `09` = 9; flags [338,339) `01` = 1; offset [339,341) `c1 04` = 577; length [341,342) `01` = 1; SHA-256 [342,374) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [374,375) `0a` = 10; flags [375,376) `01` = 1; offset [376,378) `c2 04` = 578; length [378,379) `01` = 1; SHA-256 [379,411) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [411,412) `0b` = 11; flags [412,413) `01` = 1; offset [413,415) `c3 04` = 579; length [415,416) `01` = 1; SHA-256 [416,448) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [448,449) `0c` = 12; flags [449,450) `01` = 1; offset [450,452) `c4 04` = 580; length [452,453) `01` = 1; SHA-256 [453,485) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [485,486) `0e` = 14; flags [486,487) `01` = 1; offset [487,489) `c5 04` = 581; length [489,490) `01` = 1; SHA-256 [490,522) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.

### raw-dir-symlink

- kind [78,79) `02` = 2; flags [79,80) `01` = 1; offset [80,82) `8a 04` = 522; length [82,83) `01` = 1; SHA-256 [83,115) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [115,116) `03` = 3; flags [116,117) `01` = 1; offset [117,119) `8b 04` = 523; length [119,120) `45` = 69; SHA-256 [120,152) `1f ff 59 1b bc 16 78 ad e7 e2 28 16 cd 49 f3 2d 2c e6 89 5c 1d 3b 21 3e 8e b1 ce 70 b7 53 48 b9`.
- kind [152,153) `04` = 4; flags [153,154) `01` = 1; offset [154,156) `d0 04` = 592; length [156,157) `39` = 57; SHA-256 [157,189) `fa 81 00 2d 00 f1 e9 ee e2 b9 d4 5e ee b4 27 18 52 93 99 d4 39 c2 2e c5 8e 7c aa 97 ca 90 5d 39`.
- kind [189,190) `05` = 5; flags [190,191) `01` = 1; offset [191,193) `89 05` = 649; length [193,194) `01` = 1; SHA-256 [194,226) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [226,227) `06` = 6; flags [227,228) `01` = 1; offset [228,230) `8a 05` = 650; length [230,231) `01` = 1; SHA-256 [231,263) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [263,264) `07` = 7; flags [264,265) `01` = 1; offset [265,267) `8b 05` = 651; length [267,268) `01` = 1; SHA-256 [268,300) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [300,301) `08` = 8; flags [301,302) `01` = 1; offset [302,304) `8c 05` = 652; length [304,305) `01` = 1; SHA-256 [305,337) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [337,338) `09` = 9; flags [338,339) `01` = 1; offset [339,341) `8d 05` = 653; length [341,342) `01` = 1; SHA-256 [342,374) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [374,375) `0a` = 10; flags [375,376) `01` = 1; offset [376,378) `8e 05` = 654; length [378,379) `01` = 1; SHA-256 [379,411) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [411,412) `0b` = 11; flags [412,413) `01` = 1; offset [413,415) `8f 05` = 655; length [415,416) `01` = 1; SHA-256 [416,448) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [448,449) `0c` = 12; flags [449,450) `01` = 1; offset [450,452) `90 05` = 656; length [452,453) `01` = 1; SHA-256 [453,485) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.
- kind [485,486) `0e` = 14; flags [486,487) `01` = 1; offset [487,489) `91 05` = 657; length [489,490) `01` = 1; SHA-256 [490,522) `6e 34 0b 9c ff b3 7a 98 9c a5 44 e6 bb 78 0a 2c 78 90 1d 3f b3 37 38 76 85 11 a3 06 17 af a0 1d`.

