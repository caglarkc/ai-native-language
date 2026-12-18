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

