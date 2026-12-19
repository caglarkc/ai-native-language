# Future T9 observation contract

This is a read-only check of *recorded* observations for the two DN-33 Cargo fixtures. It runs no commands, does not read observed paths, and cannot authenticate a receipt, binary, source revision, output or isolation. Passing it is not a real run, a gate decision, or full T9 (§9.10 additionally requires CLI cases, rename and reimport). No real observation is currently claimed.

Invoke `python3 -B scripts/donusturucu/t9_receipt.py --receipt RECEIPT --revision FULL_COMMIT --binary-sha256 SHA256`, supplying the expected revision and binary hash independently of the receipt. Missing inputs return 2 (blocked); invalid or unsuccessful observations return 1; structurally consistent recorded observations return 0 with the provenance limitation. A receipt marked `synthetic` is blocked by the CLI. The marker is self-reported and is not authentication.

JSON schema `t9-roundtrip-observation-v1`: top-level `origin` (`recorded`), `schema`, `fixture_commit`, `revision`, `binary_sha256`, `toolchain`, and `cases`. Each case identifies `fixture`, two ordered `fixture_hashes` (recipe, expect), absolute normalized `source_root` and `export_root`, and `source_tree` and `export_tree` each containing ordered `entries` and `digest` as in the independently authored expect file. These are snapshots supplied in the receipt, not filesystem reads. Fixture bytes are pinned at commit 8318f3ebb256178e7b7efc6d2d3209683871fa81.

Each case includes `artifact` (`path`, `sha256`), and `import` and `export` phases with actual ordered `argv`, `input`, `output`, `artifact_sha256`, `exit_code`. The executable and actual arguments are recorded; no flags are assumed beyond the command name in argv position 1. Explicit input/output links and matching artifact digest represent the observation, not proof those arguments were honored. `cargo` has `argv`, `cwd`, `exit_code`, and captured `output`. It must be the documented offline workspace command, run in export root, show a positive passing count and the specific assertion. Roots must be separate. The recorded toolchain must match repository pin `1.100.1`, but this checker cannot verify its installation or relationship to the binary.

The in-process unit tests construct synthetic observations only; they do not run Rust, Cargo, or the converter. CLI synthetic marking must not be removed to present these as evidence. The workflow that eventually produces authenticated observations and independent revision/build provenance remains future work.

Compact shape (all values are observations):

```text
{origin, schema, fixture_commit, revision, binary_sha256, binary_path, toolchain,
 cases: [{fixture, fixture_hashes, source_root, export_root,
          source_tree: {entries, digest}, export_tree: {entries, digest},
          artifact: {path, sha256},
          import: {argv, input, output, artifact_sha256, exit_code},
          export: {argv, input, output, artifact_sha256, exit_code},
          cargo: {argv, cwd, exit_code, output}}]}
```

`binary_path` is an absolute normalized path, self-attested like the rest of the receipt; both recorded phase executables must equal it, and their input and output paths must appear after the subcommand in argv. The separately supplied binary hash does not authenticate that path or its executable. Source and export roots must be distinct and non-overlapping; the artifact must be outside both. These comparisons are lexical, and do not inspect paths or resolve symlinks. Cargo summaries must appear at the start of lines, meet the pinned fixture minimum, and contain no recorded failed test or failure summary.
