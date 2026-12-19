# DN-11 independent vector coverage — preparation branch

Scope: original synthetic examples constructed independently from the approved v0.2 specification. Table entries describe **the fixture and its validation level**, not Rust/Python interoperability or completed T1. Git file SHA-256 below is over exact stored file bytes, including newline; `.hex` packet-byte hashes and offset/field breakdowns appear in the corresponding `.md` descriptions. Large input files use deterministic recipes rather than checked-in megabyte binaries. Repository contribution license applies; no separate license grant asserted.

## PLAN §9.2 and Appendix B file shapes

| Shape | Own artifact / level | Evidence and remaining limit |
|---|---|---|
| Empty project | `empty-project.hex` full packet | Python reference checked |
| Empty .rs | `empty-rs-l2.hex` full packet | L2 empty tree; Python reference checked |
| `fn main(){}`, comment, CRLF, BOM, non-UTF-8 path, L1 | `mixed-core-l1.hex` full packet; `mixed-core-l1.md` | Five independently chosen inputs, Python reference checked |
| Raw binary, symlink, empty directory | `raw-dir-symlink.hex` full packet | Python reference checked |
| Empty blob, 1 MiB, 1 MiB+1 | `large-and-negative.md`, `test_vectors.py` | Frozen repeat recipes and hashes; full packets reconstructed in RAM |
| Invalid ULEB, SHA, offsets, kind, sentinel, chunk | `large-and-negative.md`, `test_vectors.py` | Named single-byte or record edits; selected cases only |
| Deep nesting and limit | `test_linked_packet.py` | 2048-node CST section; lower record limit negative |
| Manifest families, root and nested | `prep-manifest-family.hex`, `prep-nested-manifest.hex` full packets | File-ID and kind tables; missing/wrong kind negatives. Distinct aliases are captured files, not Cargo precedence claims |

## Section and record crosswalk

| Section | Artifacts | Level and limits |
|---|---|---|
| 1 header and directory | Full packet `.hex` files and `large-and-negative.md` | Frozen full packets, standard SHA/offset arithmetic; unknown critical and complete version matrix remain |
| 2 string pool; 3 blob store; 4 file table; 5 CST; 6 TOKENS | Core full packets above, `test_prust_decoder.py`, `test_vectors.py` | Selected positive and negative cases, not exhaustive malformed or resource vectors |
| 7 STRUCT_INDEX | `prep-struct-index.json`, `prep-struct-index.md`, `test_prepared_struct_index.py` | Section profile covers classes 0–13, class-2 owner/class-13 span and two typed negatives. Synthetic node labels do not establish Rust expression validity |
| 8 PROJECT_MODEL | `prep-multiproject.hex`, `prep-multiproject.md`, `test_prepared_project.py`; `test_cross_project.py` | Full packet covers tag shapes 0–5 for one package and two files; independent two-package cross-file **record-level** fixture. Other multi-package full-packet cases remain |
| 9 MANIFEST | `prep-manifest-family.hex`, `prep-nested-manifest.hex`, corresponding tests; `test_noncore_vectors.py` | Root and nested captured file families, missing/wrong kind. More entry/span variants remain |
| 10 SYMBOL_TABLE | `linked-noncore.hex`; `prep-two-context.json`, `test_prepared_two_context.py`; `test_noncore_vectors.py` | Framing/ref examples, L1/external record examples and context-aware scope links. Symbol ID 0 is a structural placeholder; no semantic identity derivation is claimed |
| 11 OCCURRENCES; 12 SCOPES | `prep-two-context.json`, `test_prepared_two_context.py`; `noncore-11-14.md`, `test_semantic_vectors.py`; `linked-noncore.hex` | Bound/unresolved refs, two contexts, reciprocity, root/child/cross-file/preorder cases at section level; placeholder identity limits apply |
| 13 SEMANTIC_CACHE | `prep-semantic-cache.json`, `prep-semantic-cache.md`, `test_prepared_cache.py`; `prep-multiproject.hex` | Four v1 tag shapes, opaque unknown-version skip, malformed records; no-sema/cache-presence full-packet fixture remains |
| 14 IMPORT_REPORT | `prep-import-report.json`, `prep-import-report.md`, `test_prepared_import_report.py` | Seven tag shapes and seven typed negatives as section payloads; tag 6 uses a synthetic expected UNKNOWN_KIND set, not an independent parsed full-packet oracle |

A full packet containing sections 7–14 is `linked-noncore.hex`, with a deliberately unverified placeholder symbol ID. Therefore it demonstrates framing/reference behavior, not a fully semantically valid golden. Macro argument expression validity is a source-analysis constraint; structural decoder fixtures exercise only available ancestry and span checks.

## Questions and remaining evidence

- §7.5 nested manifest family interpretation was resolved for this task: every captured matching regular file is indexed, regardless of effective Cargo scope; see `manifest-scope.md`. No wire change.
- No new SPEC-SORU was identified in the bounded cache, STRUCT_INDEX and IMPORT_REPORT record profiles. Semantic symbol-ID provenance remains deliberately unverified rather than assumed.
- Still required: independently verified semantic identity for a fully valid linked packet; additional malformed/limit and linked multi-package cases; comprehensive individual record and cross-reference checks; real cross-engine comparison by the separately assigned comparator. **T1 has not passed.**

## Own frozen input/source hashes

Hashes below are file-byte hashes calculated from this branch at the parent commit; they do not include this coverage document itself.

| Path | SHA-256 |
|---|---|
| `docs/spec/vectors/empty-project.hex` | `2d531eb16e3d972281e9c1b68c3a73bfbabef6cb321d67850501479f2625a439` |
| `docs/spec/vectors/empty-rs-l2.hex` | `0d5e78a3f6a4ea7927489d25956ef476a9eeba9b3a93fc864343bdd3fcab7819` |
| `docs/spec/vectors/raw-dir-symlink.hex` | `de377bfa6c182e042f3e52bbf6bd22cfc8845ac4ddf3f4ca4e1ca598c25fa578` |
| `docs/spec/vectors/mixed-core-l1.hex` | `4a898e73c07c65da92f97a525f4ace55322212027c97bfd30fc290f3f25855fd` |
| `docs/spec/vectors/linked-noncore.hex` | `1ac4f33725a86aa0b7732cf9af6d9e9ee0d9e1a74695aa7ab39bf129fbfc64ac` |
| `docs/spec/vectors/prep-multiproject.hex` | `071e831e5b3ed1d0ce45180c7479f8968099d8dd7a7c597fff8b2c2674c532ea` |
| `docs/spec/vectors/prep-manifest-family.hex` | `1b686cb7aacef42b4cae44b6fac1558bbd6ca24af87ea12d389b87721c361e44` |
| `docs/spec/vectors/prep-nested-manifest.hex` | `b4861bb317da1a8eaaae0b29ef4afd8aab8cdcb81bac074f98b59367d90d9414` |
| `docs/spec/vectors/prep-import-report.json` | `2001e347e37fae354bfcb93cc6e8da0f3c0a1c3bd8f5ccbc69cb52efd057c200` |
| `docs/spec/vectors/prep-struct-index.json` | `77eb4d06ca675620ad2cca90ce95b65f29825e53dc0d53b3480f75640e7c3e65` |
| `docs/spec/vectors/prep-two-context.json` | `50602036d9892465a32b3fa7a46d2ba8d95676f7d69777a5998ee9d8ad49346c` |
| `docs/spec/vectors/prep-semantic-cache.json` | `e2caf8e53922f508dbd3dc427b2b0d3fa83f875f1668d21a35ea0dc1c50c3c6c` |
| `docs/spec/vectors/large-and-negative.md` | `076bda0791f3eef515bab64b108d5be09c3851b88fe4ddc9d477501ddfe16123` |
| `reference/py-decoder/test_prepared_project.py` | `bdcb721cf0c7b32499ffe5401ca8ecb60868f9be3ce963ff97b3908026f50b7e` |
| `reference/py-decoder/test_prepared_import_report.py` | `984ceb4eef63e5be1b74a1ace0143391244158e608e77a8db6fa13ff4d224ed7` |
| `reference/py-decoder/test_prepared_struct_index.py` | `0e360a0f5da3bcbac744e91c2c7c4eb04514a89b0dfd61067a82600b9eee6f7a` |
| `reference/py-decoder/test_prepared_manifest.py` | `dd8c41ddbc51223b800cb18a6d675669530a2da943316eec53abeb5d679f7d75` |
| `reference/py-decoder/test_prepared_nested_manifest.py` | `9044dbe02c6bb7b7479dab315f3084f35d607e9cd78d51801782067c3b76ec54` |
| `reference/py-decoder/test_prepared_two_context.py` | `4a00eb9c5f4c16c58c69e7fd4bd1a2b6b323abb415669958a793a98ac8460228` |
| `reference/py-decoder/test_prepared_cache.py` | `91a83130c13e256dc04123da8dc6aa57348779ed6f5c2c41a1bef9ec119a25a7` |

All tests referred to are own Python stdlib tests previously run as reported at their corresponding commits; this docs-only update does not constitute a new execution. No Rust source, Rust implementation output, other author fixtures or comparator output informed this crosswalk.
