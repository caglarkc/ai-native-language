# STRUCT_INDEX class section profile

Original synthetic, manually chosen section records from v0.2; no Rust or foreign oracle used. Python performs literal layout arithmetic and SHA-256. This is a section-only structural profile, not a valid Rust parse or a full packet: repeated FN-kind nodes and IDENT tokens provide spans, and class labels exercise record encoding, ancestry and flags. Semantic expression parsing and actual syntactic appropriateness are not claimed.

CST section bytes [0,88): `01 00 1c 00 8d 02 0d 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00 00 66 01 01 76 00`. It contains file 0, 28 preorder records; root has 13 children, one class-2 node owns the class-13 child. Every leaf token uses S0=`61`; reconstructed bytes are 13 repetitions of `61`.

STRUCT_INDEX section bytes [0,99): `0e 06 00 01 00 01 00 00 06 00 03 01 02 01 03 06 00 05 02 03 02 00 06 00 06 02 03 0d 00 06 00 08 03 04 03 03 06 00 0a 04 05 04 03 06 00 0c 05 06 05 03 06 00 0e 06 07 06 03 06 00 10 07 08 07 03 06 00 12 08 09 08 03 06 00 14 09 0a 09 03 06 00 16 0a 0b 0a 03 06 00 18 0b 0c 0b 03 06 00 1a 0c 0d 0c 03`. Byte [0,1)=count 14; each subsequent seven-byte record consists of length `06`, F=0, ordinal, span start/end, class, flags.

| Record | byte range | node ordinal | span | class | flags |
|---:|---|---:|---|---:|---:|
| 0 | [1,8) | 1 | [0,1) | 0 | 0 |
| 1 | [8,15) | 3 | [1,2) | 1 | 3 |
| 2 | [15,22) | 5 | [2,3) | 2 | 0 |
| 3 | [22,29) | 6 | [2,3) | 13 | 0 |
| 4 | [29,36) | 8 | [3,4) | 3 | 3 |
| 5 | [36,43) | 10 | [4,5) | 4 | 3 |
| 6 | [43,50) | 12 | [5,6) | 5 | 3 |
| 7 | [50,57) | 14 | [6,7) | 6 | 3 |
| 8 | [57,64) | 16 | [7,8) | 7 | 3 |
| 9 | [64,71) | 18 | [8,9) | 8 | 3 |
| 10 | [71,78) | 20 | [9,10) | 9 | 3 |
| 11 | [78,85) | 22 | [10,11) | 10 | 3 |
| 12 | [85,92) | 24 | [11,12) | 11 | 3 |
| 13 | [92,99) | 26 | [12,13) | 12 | 3 |

Negative 1: section byte 21 class-2 flags 00→01, expected `struct flags`. Negative 2: section byte 20 class-2→class-0, leaving class-13 without owner, expected `without owner`.

Source/license: original synthetic examples authored for this repository from v0.2; repository contribution license applies; no separate license grant asserted. No new SPEC-SORU identified for record framing.

JSON Git file SHA-256 `77eb4d06ca675620ad2cca90ce95b65f29825e53dc0d53b3480f75640e7c3e65`.
Test Git file SHA-256 `0e360a0f5da3bcbac744e91c2c7c4eb04514a89b0dfd61067a82600b9eee6f7a`.
