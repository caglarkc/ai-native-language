# EGT-09 offline projection: CPU candidate

`offline_handoff.LocalEnd` owns the existing authenticated release, summary,
private journal and 80-record check-only export. `initial` exposes only one
approved task prompt and scope; `submit` accepts only the corresponding bounded
declarative manifest. `reply` requires an independently authenticated exact
file-byte digest, and the existing journal reserves each response before use.
Only a verified first FAIL permits the fixed repair prompt; no second repair is
possible. The final export includes missing/failed entries; it is not a score.

`ModelEnd` consumes an individual projection and a separately authenticated
projection digest bound to a fixed independently supplied run, enforces the same initial prompt for both arms and emits a
validated manifest, never a raw completion. It does not authenticate the digest,
implement transport, manage a lease or load a model. Its generator must be
provided by the separately admitted, pinned production owner under the existing
watchdog; this candidate is not wired into that owner. An external trusted
operator must authenticate each projection, particularly turn 1, only after
local receipt verification. A separately authenticated, exact scoped FAIL permit
binds the initial projection and manifest before one repair. Hashes alone do not establish authority. Memory
state is not crash recovery; an interruption requires independent disposition.
No private release, summary, journal, authorization or oracle is transferred.
The isolated checker, separately authenticated channel, owner integration,
terminal receipt binding remain open. Both ends already use the pinned pure byte
manifest validator; isolated verifier execution and its authority remain open. Do not
use this CPU candidate as evidence that the live panel is ready.

Run `cd experiments/egitim/egt09 && python3 -m unittest test_offline_handoff`
(and repeat with `python3 -O`). Fixtures are synthetic; no Rust executes.

`LocalEnd.prepare_checked_reply` accepts only the existing check-only
PASS/FAIL plus NOT_RUN data contract, bound to the stored request and action.
The independently authenticated outcome digest is SHA-256 of canonical JSON
bytes (`fh.encoded`); invalid or interrupted preparation permanently reserves
the turn. It writes only the fixed owned reply path. `LocalEnd.reply` separately
checks the exact reply bytes. This adapter does not authenticate the issuer or
run a verifier. The test-only subprocess fixture carries canonical projections,
manifest results and one permit between two processes; its digests are test
fixtures and do not provide live authority.

A consumed outcome also requires a separately persisted prepared-reply digest;
missing or interrupted preparation cannot be completed by inserting a reply file.

`trusted_entry._open_owned_projection_callback` is an internal integration seam,
not a live entry. It reuses the admitted EGT-08 model/checkpoint/profile/lease
context and the same guarded generator as `open_pair`, without taking custody,
release, summary or journal inputs. A separately authenticated scope binds the
run, profile, active lease and inference authorization, accepted EGT-08 digest,
and fixed projection source digest. `ModelEnd` validates each individually
pinned projection and repair permit. The CPU test uses the normal admission
function with synthetic records and a mocked generator; it does not establish a
GPU result. The existing owned supervisor does not yet expose this seam: fixed
bounded IPC, independent channel authentication, lifecycle/termination proof,
and local custodian export binding are still required before live use.

`trusted_entry.open_owned_projection` now starts the same fixed owned worker,
with a distinct projection-only typed mode and the same run-exclusive claim,
lease watchdog, deadline and group reaping. Its output is a separately scoped
worker-only terminal record (`outcome=closed`), with a result count and a
transcript hash over acknowledged projection/result digests. It does not assert
that 80 checks ran, a local export exists, or any evaluation succeeded. The
local custodian still owns `LocalEnd.finish` and its 80-record result. The CPU
fixture passes 40 synthetic tasks through both arms with one check-only repair;
the fixture check outcomes and hashes are not external authority. Live use
still requires independently authenticated projection/permit/result channels,
real custody and isolated verifier, a pinned model and all resource gates.
