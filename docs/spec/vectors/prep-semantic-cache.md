# SEMANTIC_CACHE section profile

Original synthetic manually selected records from v0.2; no Rust, semantic analyzer or foreign fixture consulted. This is a section-level byte fixture, not a complete packet or evidence of semantic correctness. Context 0 exists; F0 is a normal file containing byte `61`; span [0,1); sorted UTF-8 pool IDs 0–3 are `61`, `62`, `63`, `64`. Values are generic informative strings and do not assert actual derived types/signatures.

| Case | Exact section bytes | Expected |
|---|---|---|
| valid_v1_hex | `01 04 06 00 00 00 00 01 00 06 00 01 00 00 01 01 06 00 02 00 00 01 02 06 00 03 00 00 01 03` | accept v1 four records |
| unknown_version_hex | `02 ff ff` | skip entire opaque unknown version |
| duplicate_hex | `01 02 06 00 00 00 00 01 00 06 00 00 00 00 01 00` | reject record order |
| bad_string_hex | `01 01 06 00 00 00 00 01 04` | reject string reference |
| bad_context_hex | `01 01 06 01 00 00 00 01 00` | reject context reference |
| bad_length_hex | `01 01 07 00 00 00 00 01 00` | reject truncated record |
| bad_version_hex | `80 00` | reject noncanonical ULEB |

Valid profile offsets: version [0,1)=01, record count [1,2)=04. Records each occupy seven bytes: length=06 and six single-byte payload fields context, tag, file, span start, span end, string ID. Record 0 [2,9) tag0 derived type→S0, record 1 [9,16) tag1 signature→S1, record 2 [16,23) tag2 derive item→S2, record 3 [23,30) tag3 expansion preview→S3. Unknown version 02 has opaque trailing ff ff and is skipped after outer section checksum verification.

JSON file SHA-256 `e2caf8e53922f508dbd3dc427b2b0d3fa83f875f1668d21a35ea0dc1c50c3c6c`; test file SHA-256 `91a83130c13e256dc04123da8dc6aa57348779ed6f5c2c41a1bef9ec119a25a7`. Original repository contribution; repository license applies, no separate grant asserted. No-sema section-presence behavior is implemented by existing decoder but this section-level profile does not itself exercise full header/section presence; full packet, semantic validity and T1 remain outside this fixture. No new SPEC-SORU in this bounded scope.
