# Batch handoff (CPU preparation)

The trusted single operator persists 80 release-bound initial prompts, submits bounded actions, consumes strict check-only replies, and allows one repair only after initial FAIL with the fixed sanitized message and original task. `finish` closes the batch and writes 80 custodian records: only PASS check actions are exported, all missing/invalid/failing cases remain missing_or_failed. It produces no behavior boolean or score. The custodian alone evaluates behavior. Keep these files private; hashes bind contents but do not authenticate their source. No concurrent writers are supported.

This CPU protocol has not run a sealed panel. The manager must still integrate an independently reviewed readiness-gated `PairedGenerator`, custody transfer, and crash recovery. Interrupted writes fail closed and may leave an incomplete batch; no silent replay. No model/GPU is started by this module.
