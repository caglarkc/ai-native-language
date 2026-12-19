# Batch first stage (CPU preparation only)

`batch_stage.plan` persists 80 release-bound initial prompts, using the existing paired prompt bytes and bound shots. `submit` reserves one initial turn and emits an existing check ABI request only for a valid action. Files and transport require trusted private custody; SHA-256 binds data but does not authenticate its source. Never log or publish their contents. Public tests are synthetic.

This is **not** an executable end-to-end evaluation. The manager must supply authenticated release and shot hashes and a separately reviewed, readiness-gated `PairedGenerator` caller. Missing outputs are failures, not fabricated scores. Durable reply ingestion, one original-snapshot repair, final PASS-only custodian export, missing-result accounting and crash/restart reconciliation remain to implement and independently test. Do not run a model or a sealed panel with this partial stage.
