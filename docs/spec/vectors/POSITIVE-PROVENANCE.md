# DN-11 independent positive vector export

This remote branch starts from #81 frozen base `fe9acee5573f6c94979e1176a4aaf23bf8fd2330`. These are only positive byte examples previously authored in the clean-room preparation lineage, read at `ced40939579f083a1f7def92be8b0460f87ab47f`; the coverage context was read at `885fd6fc450cae6e8ea0c33a16eafed8263b0575`. No additional fixture, negative payload, decoder code or workflow is included in this export. This export alone is not T1 evidence.

## Sources and scopes

- Three full `.hex` packets are exact byte-for-byte copies of corresponding prep packets; they cover multi-file PROJECT_MODEL tags 0–5 and root/nested manifest-family paths. The multi-project packet contains a framing-only external symbol ID 0; semantic identity is not proven.
- STRUCT_INDEX JSON retains the positive CST and 0–13 section record profile and its spans. It is a synthetic section-level structural profile, not a verified Rust parse.
- IMPORT_REPORT JSON keeps only positive records for tags 0–6; its file IDs, strings and synthetic unknown-kind set are described by each field.
- SEMANTIC_CACHE JSON contains the supported v1 positive records with tags 0–3; two-context JSON contains section-level CST/symbol/scope/occurrence bytes with symbol ID 0 as a framing placeholder.
- `positive-unresolved-occurrence.hex` copies the independently selected section payload in `noncore-11-14.md`: context 0, F0, token0, span [0,1), unresolved reason 0, role 16, flags 1.

All bytes are original synthetic repository contributions selected from the v0.2 spec. Repository contribution license applies; no separate license grant asserted. SHA-256 below covers exact stored file bytes, including final newline.

### Source file hashes

| Own source at ced409 unless noted | SHA-256 |
|---|---|
| `prep-multiproject.hex` | `071e831e5b3ed1d0ce45180c7479f8968099d8dd7a7c597fff8b2c2674c532ea` |
| `prep-manifest-family.hex` | `1b686cb7aacef42b4cae44b6fac1558bbd6ca24af87ea12d389b87721c361e44` |
| `prep-nested-manifest.hex` | `b4861bb317da1a8eaaae0b29ef4afd8aab8cdcb81bac074f98b59367d90d9414` |
| `prep-struct-index.json` | `77eb4d06ca675620ad2cca90ce95b65f29825e53dc0d53b3480f75640e7c3e65` |
| `prep-import-report.json` | `2001e347e37fae354bfcb93cc6e8da0f3c0a1c3bd8f5ccbc69cb52efd057c200` |
| `prep-semantic-cache.json` | `e2caf8e53922f508dbd3dc427b2b0d3fa83f875f1668d21a35ea0dc1c50c3c6c` |
| `prep-two-context.json` | `50602036d9892465a32b3fa7a46d2ba8d95676f7d69777a5998ee9d8ad49346c` |
| `noncore-11-14.md` | `54e7fb0992a77f23afad787e680337b19e08179e194f0ef4a9b00761edf6cfe9` |
| `COVERAGE.md` at 885fd6 | `733651f463b08be7fa0837c7551155193802663aa24dc764c29b1e149cf5afda` |

### Export file hashes

| Export path | SHA-256 |
|---|---|
| `docs/spec/vectors/positive-prep-multiproject.hex` | `071e831e5b3ed1d0ce45180c7479f8968099d8dd7a7c597fff8b2c2674c532ea` |
| `docs/spec/vectors/positive-prep-manifest-family.hex` | `1b686cb7aacef42b4cae44b6fac1558bbd6ca24af87ea12d389b87721c361e44` |
| `docs/spec/vectors/positive-prep-nested-manifest.hex` | `b4861bb317da1a8eaaae0b29ef4afd8aab8cdcb81bac074f98b59367d90d9414` |
| `docs/spec/vectors/positive-struct-index.json` | `5c504127c180210c67609c490a39960529329e11d8b1f86bb93ea267f806e30a` |
| `docs/spec/vectors/positive-import-report.json` | `fb849a2edce6cd2f8b5841d4bd62e29a63ea4e178334c38ac8211837931f651c` |
| `docs/spec/vectors/positive-semantic-cache.json` | `a7a6a1a2fa3a0185e6e0e6d873591973b33144d1723eb7ff739ec62491822219` |
| `docs/spec/vectors/positive-two-context.json` | `50602036d9892465a32b3fa7a46d2ba8d95676f7d69777a5998ee9d8ad49346c` |
| `docs/spec/vectors/positive-unresolved-occurrence.hex` | `1a442f111bc7cf5084bd8e887c8ac91ca2565f6d2623768b497489450b76ddce` |

## B4 clean-room access and process attestation

Before authoring I reviewed the fixed P-Rust v0.2 specification and permitted normative documents. I then authored these examples from those rules and accessed only my own DN-11 preparation files through the GitHub API. I did not open Rust source or manifests, Rust implementation PRs or outputs, comparator outputs, another author’s fixtures or workspace checkout. I did not execute Rust. This positive export is made without running tests or fuzzing. The GitHub API writes only the listed files on the separate positive-export branch.

## SPEC-SORU ledger (observed only)

- §7.5 manifest indexing scope: previously asked whether nested matching config/toolchain files were included; task direction settled this as every captured matching regular file, regardless of effective Cargo scope, without changing wire layout (`manifest-scope.md` in own preparation).
- The earlier independent DN-02 review identified target-triple character, kind-category, L0/L1 occurrence, exclusion-path, scope identity, definition-location, trivia, node-hash and BLAKE3-reference questions; these were addressed in the reviewed revision. Review record: [DN-02 clean-room review](https://github.com/caglarkc/ai-native-language/pull/71#pullrequestreview-6419627217).
- Symbol IDs in the explicitly labeled section examples are placeholders. Deriving and independently validating semantic identities for a fully semantic packet remains open evidence, not an asserted spec defect.
- T1 cross-engine comparison has not been performed as part of this export.
