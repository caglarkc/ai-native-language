# DN-11 Appendix B coverage (partial)

These independent expectations are decoded by the Python reference only. No Rust comparison has been run; **T1 is not passed**. "Record" means a section payload in a unit test, not a full `.prust` packet. The tests also include negative variants as stated below.

| Required scenario | Artifact and level | Status / gap |
|---|---|---|
| Empty project | `empty-project.hex`, `test_vectors.py::test_frozen_packets` | Full packet |
| Empty .rs | `empty-rs-l2.hex`, same test | Full packet, L2 |
| fn main, comment, CRLF, BOM, non-UTF-8 path, L1 | `mixed-core-l1.hex`, same test | Full packet; non-UTF-8 path is L0 content |
| Raw file, symlink, empty directory | `raw-dir-symlink.hex`, same test | Full packet |
| 1 MiB and 1 MiB + 1 chunks | `large-and-negative.md`, `test_vectors.py::test_large` | Exact repetition recipe, full packet reconstructed in RAM |
| Invalid ULEB, section offset/hash, tree hash, sentinel, unknown kind, chunk count | `large-and-negative.md`, `test_vectors.py::test_negative_edits` | Exact edit recipes; section digest repaired where needed |
| Sections 2–6 | Core packets above plus `test_prust_decoder.py` | Positive records and selected negatives; more malformed nesting and cross-file chunk cases remain |
| STRUCT_INDEX 7 | `noncore-7-10.md`, `test_noncore_vectors.py` | Record-level class 2/13, orphan and overlap; opaque classes have same record shape but class/flag boundaries and real source macro argument fixtures remain |
| PROJECT_MODEL 8 | `noncore-7-10.md`, `test_noncore_vectors.py` | Package and target records; distinct tag 2 feature list, tag 3 dependency, tag 4 membership and tag 5 link fixture/cross-reference coverage remain |
| MANIFEST 9 | `noncore-7-10.md`, `test_noncore_vectors.py` | Record/entry, missing and mismatched kind; Cargo.lock, config, toolchain path variants and nested paths need fixtures |
| SYMBOL_TABLE 10 | `noncore-7-10.md`, `test_noncore_vectors.py` | Definition and scope references, bad token definition and missing reciprocal member; L1 and external definition variants remain |
| OCCURRENCES 11 | `noncore-11-14.md`, `test_semantic_vectors.py` | Bound and unresolved, bad reference and span; L1 and context-separation fixtures remain |
| SCOPES 12 | `noncore-11-14.md`, `test_semantic_vectors.py` | Root/cross-file child and wrong root order/parent; same-file containment and non-preorder descendant case need durable explicit fixtures |
| SEMANTIC_CACHE 13 | `noncore-11-14.md`, `test_semantic_vectors.py` | Version 1 all four tags, unknown-version skip and bad tag; full packet including cache still needed |
| IMPORT_REPORT 14 | `noncore-11-14.md`, `test_semantic_vectors.py` | All seven tag shapes, missing L0/unknown and bad refs; individual malformed fields/duplicate and full-packet combinations remain |

Remaining broader evidence: a nonempty full packet with linked 7–14 sections, explicit ID and reference mismatch cases, deeper CST/limit cases, and independent cross-engine T1 comparison. Macro expression parsing is a source-analyzer obligation; this reference checks available structural ancestry and spans, not Rust expression semantics. Scope ordering and report claims need further independent adversarial tests. See `README.md`, `mixed-core-l1.md`, `large-and-negative.md`, and noncore documents for exact bytes and assumptions.

## Additional record coverage

`test_noncore_vectors.py::test_project_distinct_tags_and_refs` covers all six PROJECT_MODEL tag shapes and a missing target. `test_manifest_path_variants` covers Cargo.lock, both config and both toolchain path spellings and missing records. `test_symbol_l1_and_external` covers L1 token definitions and external definitions with an out-of-range token negative. `test_semantic_vectors.py::test_occurrence_l1_context_isolation` covers L1 context binding and wrong-context rejection. `test_scope_same_file_and_preorder` covers same-file containment and non-preorder descendants. These tests extend the table above where it says those record cases remain. They do not make a linked non-core full package or prove semantic equivalence.

## Linked packet and finite depth

`linked-noncore.hex` and `.md` fix one full packet containing sections 7–14, linked file/node/symbol/scope/occurrence/cache and import-report framing. Symbol ID 0 is deliberately a framing placeholder, not a verified semantic BLAKE3 identity; therefore it is not a fully semantic-valid golden. `test_linked_packet.py` checks the source tree and mutations: section 11 payload byte 8 binds nonexistent symbol 1, section 12 payload byte 10 names nonexistent symbol 1; only each changed section SHA is recomputed. A finite 2,048-node CST is tested iteratively with a lower record-limit negative.

Still missing: complete packet with independently computed semantic identity, full PROJECT_MODEL tag combinations and cross-file references in one packet, all distinct negative section variants and bounded resource cases, and independent Rust/Python cross-engine T1 evidence. No T1 pass is claimed.
