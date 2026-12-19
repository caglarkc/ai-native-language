# Synthetic diagnostic operator — candidate

Explicit run requires an independently approved immutable plan and existing
entitlement. Hashes are integrity identifiers, not human authorization.
One source tree is at secondary.root/repo nested under primary.root; leases
share model, environment, cache and allocation. Short-lived per-phase approvals
are derived from the already approved plan; no new purchase or automatic retry.
Operator claims are exclusive and failures stop the remaining phases. This
candidate has not run on a live GPU or passed independent admission review.

Admission errors before an operator claim are redacted and dispatch no phase.
After a claim, finalization failures attempt a redacted finalize ledger event;
if ledger I/O fails, a claim without success is inconclusive and cannot retry.
