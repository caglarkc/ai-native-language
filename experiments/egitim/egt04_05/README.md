# EGT-04/05 preliminary harness

Issue #85. CPU preparation only: EGT-02/18 independent verifier and sealed-panel
acceptance are still open. No generated code is executed by this module.
request() wraps EGT-01 rows into deterministic whole-file UTF-8 byte actions.
user_turn accepts only caller-sanitized cargo-check diagnostics, never hidden test
results; the trusted bridge must enforce this externally.

encode() checks token-level prefix parity, distinct pad/EOS, terminal EOS, one
BOS, no truncation, and reserves 384 output tokens for every prompt including
repair. collate() sets prompt and padded labels to -100. Both branches must use
the exact same prompt and decoding configuration. Receipt/bridge validation,
schema/path/revision/atomic update and custodian controls still require EGT-02/18.

sft.build_trainer() constructs the planned BF16 LoRA trainer; it does not train
or manage checkpoints. Gate hashes only acknowledge previously verified evidence,
and do not authenticate it. Caller must verify EGT-03 environment, source hashes,
full gates, available disk and hardware; only manager may run EGT-07 on authorized
GPU. Full optimizer/sampler checkpoint bridge, last partial batch and fresh-process
restore parity require real tests before EGT-05/07 acceptance.
