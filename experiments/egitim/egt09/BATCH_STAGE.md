# Batch handoff (CPU preparation)

The trusted single operator persists 80 release-bound initial prompts, submits bounded actions, consumes strict check-only replies, and allows one repair only after initial FAIL with the fixed sanitized message and original task. `finish` closes the batch and writes 80 custodian records: only PASS check actions are exported, all missing/invalid/failing cases remain missing_or_failed. It produces no behavior boolean or score. The custodian alone evaluates behavior. Keep these files private; hashes bind contents but do not authenticate their source. No concurrent writers are supported.

This CPU protocol has not run a sealed panel. The manager must still integrate an independently reviewed readiness-gated `PairedGenerator`, custody transfer, and crash recovery. Interrupted writes fail closed and may leave an incomplete batch; no silent replay. No model/GPU is started by this module.


The opt-in `trusted_entry.open_check_batch` joins the admitted paired model and
this check-only protocol. Its source approval pins the batch and handoff modules
as well as the verifier manifest. It creates one private owned exchange under the
authenticated runtime root, and freezes the existing task, shots, target and
identical initial prompt for both arms. A bounded full typed reply is read once
from that exchange and verified against the independently conveyed custodian
SHA. Only an admitted first FAIL allows the fixed repair suffix, once. The
manager remembers admissions for the lifetime of the context, so files alone
cannot authorize a repair or checked export. An interrupted run fails closed.
The final 80-record file is for the custodian, with no behavior result or score.

The digest argument must come from the separate authenticated custodian
channel, not from the reply file, model, or request. That live channel, owned
check-only verifier bridge and process watchdog still require independent
production integration and acceptance. CPU fixture success does not authorize
a sealed panel or prove that the external channel exists. No raw completion is
logged or returned by the check batch entry. The trusted runtime root remains
single-writer and private.

Initial and custodian batches are separately bounded to 80 individually bounded
records plus framing. This allows a legitimate aggregate larger than a single
receipt while retaining the existing per-record and receipt limits. Final
serialization is checked before the close marker is written. I/O failures and
interruptions still fail closed and are not silently retried.

The production `open_check_batch` now admits the pinned acceptance and custody
before starting its fixed owned worker. The child independently repeats those
checks; the same source approval must include the worker and supervisor. An
exclusive owner claim is retained even after failure; no restart or journal
erasure is implied. A deadline alarm and owner lease monitor cover idle waits,
and only the owned process group is terminated. I/O and process shutdown are
bounded; uncertain termination is failure, not success.

A custodian export alone is not a completed handoff: the independently trusted
consumer must also verify the owner's terminal receipt has `outcome=complete`,
`reaped=true`, matching run, lease, release and export SHA-256. A failed, absent,
late or mismatched receipt leaves any partial export unusable. A complete
80-record export may still contain `missing_or_failed` individual results.
The separately authenticated live custody and isolated check bridge remain
external requirements. These CPU tests do not establish a live evaluation.

The owner observes leader exit with `waitid(..., WNOWAIT)` on Linux and macOS,
keeps its PID reserved while checking and signalling the owned process group,
and only then reaps it. A bounded `ps` snapshot must show no live group members;
unknown inspection or a foreign member fails closed. On Darwin, a signal error
for an exclusively zombie group is accepted only after that snapshot confirms
there are no live members. No group signal is issued after leader reaping.
