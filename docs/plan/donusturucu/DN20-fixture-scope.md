# DN-20 ordinary L2 fixture scope

The explicit allowlist pins 229 independently authored DN-23 cases at `8293b17ec67c1183aff2fe7311fb67bbfdc1d7d6`. Source is data only: the harness does not compile or execute fixture source. Every expected byte sequence is independently specified; when a stored source SHA-256 exists it is checked, otherwise the hash is calculated from independently specified expected bytes. The driver reports each case and totals even on failure.

| Category | Selected | Catalog total |
| --- | ---: | ---: |
| bytes | 17 | 28 |
| comments | 24 | 24 |
| editions | 17 | 24 |
| expressions | 2 | 2 |
| items | 52 | 52 |
| literals | 43 | 43 |
| unicode | 24 | 24 |
| macros | 50 | 50 |
| malformed, opaque, project, semantic, size | 0 | 159 |
| Total | 229 | 406 |

Selection requires independently specified L2 bytes, parse-valid metadata, an inline regular lib.rs and consistent edition. For comments/doc-include only the explicit lib.rs recipe entry is projected; the separate doc.txt is neither read nor resolved and is outside the result. Macro and opaque cases cover only the outer nonsemantic CST byte preservation; no macro expansion, name resolution, fixture compilation or execution, or DN-22 opacity assertion is performed. The [Rust Reference on attributes](https://doc.rust-lang.org/reference/attributes.html) and [Rust By Example on raw identifiers](https://doc.rust-lang.org/rust-by-example/compatibility/raw_identifiers.html) provide syntax context, not semantic validation.

The remaining 177 catalog cases are outside this run: 159 in malformed, opaque, project, semantic and size categories, plus nine L0 raw-byte cases, two conditional lone-CR cases, and seven expected edition parse errors. Project projections and conditional cases remain unresolved. DN-20 and T2 remain open pending full acceptance. Earlier 11/11 evidence at `da8dc7e2543d148cd4a2c0d71669bfb34ed24831`, Ubuntu run 50428008750 and Rust run 50428008782, remains separate.

Published project capture evidence is separate: #114 at `c0da1e4d8ff5f9cf7b224085cdc39a3e8df52ee1`, run 50426813577 reported 58 pass, zero fail and zero unsupported with fixture pin `296636e47c6a557f1afaf2a926b5db9ceae46f6b` and independent Python `ced40939579f083a1f7def92be8b0460f87ab47f`; Rust run 50426813500 passed Ubuntu and macOS. This does not close DN-30 or T9.

Design dependencies: DN-21 (L1 and reason/report) and DN-22 (STRUCT_INDEX and opacity) depend on DN-20. DN-31 (PROJECT_MODEL/MANIFEST, workspace editions and links) depends on DN-20 and DN-30; DN-32 (verified atomic export) on DN-21 and DN-30; DN-33 (CLI and T9 with separate input/output Cargo assertions) on DN-31, DN-32 and DN-22.

Prior 164/164 fixture evidence: run 50428991409, subject `489f3330d0e00a16f46de90433fe1a6259757774`, fixture pin `296636e47c6a557f1afaf2a926b5db9ceae46f6b`. This proof does not establish results for the expanded 166-case candidate.

Prior 166/166 fixture evidence: run 50429894996, subject `c630981847cd47a30d6559455ce6cb18ecf881d8`, fixture pin `246eff766ac0ed1fbadcfa4dce0eaa664a77a1f5`. It is separate from this 171-case candidate.

Prior 171/171 fixture evidence: run 50430911223, subject `6a46007e7c27e482c3d49652dcf2c50aee521730`, fixture pin `8293b17ec67c1183aff2fe7311fb67bbfdc1d7d6`. This is separate from the 229-case candidate.

Separate from the 229 nominal cases, this CI measures the `app/src/lib.rs` entry of `project/virtual-workspace` as a single `lib.rs` L2 source projection, using only its explicit recipe entry, independently specified expected bytes and edition-2021 analysis profile. It does not check project paths, Cargo metadata or the full tree. Two further conditional observations, `bytes/bare-cr` and `bytes/mixed-newlines`, use their independent source bytes and edition 2024. Their catalog L2-if-lossless classification is unchanged; outcomes are reported separately and no fallback is claimed. The [Rust Reference comment grammar](https://doc.rust-lang.org/reference/comments.html) and [input-format rules](https://doc.rust-lang.org/reference/input-format.html) describe the relevant ordinary syntax.

Outstanding group 2 includes seven edition parse-error cases, 25 malformed and 28 conditional opaque cases (DN-21/DN-22). Group 3 contains 44 semantic and three resource/size cases needing owner profiles. The other 60 conditional project per-file projections remain outside this observation. No gate is closed.

Earlier 229/229 evidence: run 50432297259, subject `944e7d598e00266c933aa88465b4d26d69b587fc`, fixture pin `8293b17ec67c1183aff2fe7311fb67bbfdc1d7d6`.
