# Independent test-input inventory

All listed inputs are original synthetic examples authored for this repository from the v0.2 spec; no external project source or fixture was copied. No separate license grant is asserted here; use the repository license applicable to contributions. SHA-256 covers the exact Git file bytes, including final newlines, not decoded packet bytes. Large binary packet inputs are specified by the listed recipe/test rather than committed as large files.

| Path | SHA-256 (Git file bytes) |
|---|---|
| `docs/spec/vectors/empty-project.hex` | `2d531eb16e3d972281e9c1b68c3a73bfbabef6cb321d67850501479f2625a439` |
| `docs/spec/vectors/empty-rs-l2.hex` | `0d5e78a3f6a4ea7927489d25956ef476a9eeba9b3a93fc864343bdd3fcab7819` |
| `docs/spec/vectors/raw-dir-symlink.hex` | `de377bfa6c182e042f3e52bbf6bd22cfc8845ac4ddf3f4ca4e1ca598c25fa578` |
| `docs/spec/vectors/mixed-core-l1.hex` | `4a898e73c07c65da92f97a525f4ace55322212027c97bfd30fc290f3f25855fd` |
| `docs/spec/vectors/linked-noncore.hex` | `1ac4f33725a86aa0b7732cf9af6d9e9ee0d9e1a74695aa7ab39bf129fbfc64ac` |
| `docs/spec/vectors/large-and-negative.md` | `076bda0791f3eef515bab64b108d5be09c3851b88fe4ddc9d477501ddfe16123` |
| `reference/py-decoder/test_cross_project.py` | `b699ebc351757314c17fb60d6f6b4355f85336f919591ed5bf5fdd4af891c7fb` |
| `reference/py-decoder/test_vectors.py` | `70df149bc8ed363efbdea58918d6236d8743c97380469d9865781ded5aa76d22` |
| `reference/py-decoder/test_noncore_vectors.py` | `64863a38ef83bcb64b7a0df4895d4f2b65f88578939bb8be9074d7c64b396461` |
| `reference/py-decoder/test_semantic_vectors.py` | `ff5ed43a4c43e5fce08cb2d68e46cae7f9653e4de5feae77f15a76b02b9fa475` |
| `reference/py-decoder/test_linked_packet.py` | `8bcd4c6c98f57b402b69b82568197dd00d5176fdae6ddcacfad2af6ceefcada6` |

The linked-noncore packet contains a framing-only symbol ID; no independent semantic BLAKE3 identity provenance is asserted. Inputs are not evidence of T1 interoperability.
