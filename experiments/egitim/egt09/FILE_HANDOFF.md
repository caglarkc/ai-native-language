# EGT-09 file exchange (CPU preparation)

Issue #115. The independent custodian supplies the finally released 40 public
task descriptors and their separately authenticated SHA-256. Release schema 1
contains panel_commitment and tasks; the canonical digest binds all task fields.
Both arms use these descriptors. No behavior vectors, expected answers, secret
oracle or behavioral scores belong in the exchange. The custodian independently
owns 40 paired outcomes including failures and missing outputs. This preparation
does not run a model or complete EGT-09.

A single trusted operator and access-controlled local exchange/journal directory
are prerequisites. Authenticate the release SHA separately: SHA alone does not
authenticate authors. Never put these files in Git, Colab or logs. No concurrent
operator or untrusted writer may access the directory. Do not delete or modify
journal records mid-run. Partial records, interruptions and duplicates fail
closed and require independent custodian disposition, not journal erasure.
The responder atomically publishes bounded JSON with schema, request_sha256 and
PASS/FAIL only after isolated checking; this module does not authenticate the
responder or execute a verifier.

Pass `exchange.checker(task_id, arm, await_reply)` as check to
`paired.evaluate`. The callback waits for the reply without interpreting
diagnostics. An initial FAIL alone permits evaluate's fixed sanitized message
and one retry on the original task. PASS permits one `export_checked` to the
custodian; it is check-only, never behavioral success. The custodian must
independently verify release, action, provenance and membership. CPU tests do
not establish real isolation or identity.

Run `cd experiments/egitim/egt09 && python3 -m unittest test_file_handoff`.

The operator independently receives and authenticates both the task descriptor release and the paired summary release digests. Membership and sealed commitment must match exactly; both digests are journaled and each check request carries both. The synthetic end-to-end test supplies mock custodian outcomes only. Real custody, outcomes and verifier remain open.
