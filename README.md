# AI Native Language

**An experiment in giving AI models a structured way to edit Rust.**

AI coding tools need to make precise changes while respecting the language, the surrounding project, and the parts of a file that should stay untouched. AI Native Language is exploring whether a Rust-specific representation and explicit edit actions can make those changes more reliable and easier to validate.

The current direction is **P-Rust**, a proposed lossless, structural representation of Rust source. A model would work with targeted edit actions and symbol references. The resulting source would then be checked with Rust's own tools. The research question is whether this approach improves correctness and efficiency on real tasks compared with a plain Rust baseline using structural edits.

> **Project stage** — The direction and v0.1 scope are specified. The P-Rust implementation and model training have not started. Its benefits remain hypotheses, and no token, speed, or accuracy gains have been demonstrated for P-Rust.

## How the proposed system works

```text
Rust project
    ↓ import
Lossless syntax tree + structural and symbol indexes
    ↓ targeted model edit actions
Updated representation
    ↓ emit and validate
Rust source → cargo check → cargo test
```

The v0.1 design stores the complete lossless syntax tree, including comments and whitespace, in a compact binary format. A structural index provides addressable edit targets. Compiler-derived information such as inferred types is intended to inform edit constraints through a separate context layer. Untouched regions must remain byte-for-byte identical, while changed items follow deterministic formatting rules.

Rust macros are opaque by default. The specification allows structural access to arguments of selected standard macros, with an opaque fallback if parsing fails. Unsafe and FFI-related constructs have explicit boundaries, and unsupported constructs must produce explicit errors. The detailed rules and exceptions are in the [v0.1 specification](docs/spec/P-RUST-v0.1.md).

### A conceptual edit

Suppose a task asks the system to change one expression inside a function. In the planned workflow, it identifies the function and target node, checks the expected revision and node hash, and proposes a `replace_expr` operation. The system would reject a stale or invalid target, emit the edited Rust, and run the relevant checks. Unchanged source, including its comments and formatting, is intended to remain intact.

The example illustrates expected behavior. A runnable implementation is a future milestone.

## What success would look like

The first milestone is a Rust crate using `ra_ap_syntax` for lossless parsing and an LEB128 codec to serialize the representation. It is intended to import and re-emit supported source, apply edits, and report clear failures. The specification defines acceptance tests for byte-exact round trips, explicit rejection of unsupported syntax, edit behavior, formatting, and codec robustness. Project-level handling includes modules, `Cargo.toml`, and test files.

A later pilot will compare P-Rust with plain Rust plus structural edits on the same tasks. Planned measures include edit validity, `cargo check` and test outcomes, and efficiency. The specification sets a preliminary compile-pass target for an untrained-model pilot, which remains unverified. Failed attempts and repair rounds must remain visible in the results. Any future token or speed claims require measured evidence under comparable conditions.

The proposed sequence is to build and validate the representation and edit pipeline, establish a baseline, then explore model adaptation and compiler-feedback training. Data sources, licensing, model choice, budget, and a new Rust CI plan remain open decisions. See the [decision record](docs/decisions/D13-rust-tek-hedef.md) and [transition report](docs/research/2026-12-02-rust-gecis-raporu.md) for the rationale and open questions.

## Repository guide

- [P-Rust v0.1 specification](docs/spec/P-RUST-v0.1.md) — intended scope, representation, edit actions, and acceptance criteria.
- [D13 decision record](docs/decisions/D13-rust-tek-hedef.md) — the move to a single Rust target and its design decisions.
- [D15 decision record](docs/decisions/D15-yapisal-sozcuk-2-8-6.md) and [structural word layout (2 + 8 + 6)](docs/spec/P-RUST-B-sozcuk-2-8-6.md) — the accepted 16-bit token layout for a later model-vocabulary stage. It does not change v0.1, and its gains are unmeasured.
- [Transition report](docs/research/2026-12-02-rust-gecis-raporu.md) — background and unresolved work.
- [Status and evidence log](docs/operations/STATUS.md) — project history and current status.
- [Legacy inventory](docs/LEGACY.md) — the earlier multilingual prototype, experiments, plans, and CI.

Most detailed project documents are currently in Turkish. The earlier multilingual code and experiments remain in the repository as historical work. They do not establish P-Rust functionality or validate its proposed benefits. The existing CI covers legacy plan integrity and Java workflows. Rust-specific CI is still to be established.

## Contributing

Start with the specification and decision record, then discuss a proposed change in an issue. Useful early contributions include reviewing lossless round-trip requirements, identifying difficult Rust fixtures, improving evaluation design, and challenging assumptions with reproducible evidence. Follow the repository's [working rules](AGENTS.md) and [GitHub workflow](docs/operations/WORKFLOW.md). The documentation records targets and proposals separately from test results.

For the existing plan integrity check, run `python3 scripts/validate_plan.py`. This checks legacy governance consistency and does not validate the P-Rust implementation.

## License

A project license has not yet been selected. No open-source license grant is currently provided for this repository. Third-party materials retain their own applicable terms.

The converter and model-training pipeline are planned, not verified as implemented. See the [current status and open decisions](docs/operations/STATUS.md) and [converter plan](docs/plan/donusturucu/PLAN.md).
