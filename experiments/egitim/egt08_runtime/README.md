# EGT-08 single SFT candidate

Issue #99. This is an unexecuted manager-only production integration, not a
completed run or an authorization to train. Independent EGT-02/03/04/06/07/17/18,
F00, source, profile and account evidence remain mandatory. No GPU or model has
been used by these tests.

The manager runtime binds a permanent one-SFT ledger claim in the approved
runtime root and a durable SingleRun claim to a hash-pinned request,
capsule, source bundles and owned watchdog supervisor. The child independently
verifies these inputs, installed package metadata, model files, live lease and
observed GPU/software profile before loading the approved tokenizer and EGT-01
128 train/16 dev rows. The 32-update Trainer records sample order, performs
resource checks at update boundaries and publishes full checkpoints at 16/32.
Only a separately verified checkpoint receipt can complete the run or mark a
single same-run environmental interruption resumable. Resume requires a new
explicit phase approval; no error is automatically classified as environmental.

Tests use CPU mocks only. Actual Trainer callback order, checkpoint
completeness, fresh-process restore, hardware fit and budget consumption remain
unproven. The approved bootstrap/source hashes must be checked before importing
the manager adapter. No executable training command is supplied until independent
review, CI and the live gates have passed. integration.start_production remains
closed and is not the entry point for this candidate.

An unknown worker failure never triggers recovery. A manager may explicitly
supply a short-lived, independently authenticated environmental witness only
after the owned supervisor records a reaped failed child and the last published
step16 checkpoint passes EGT-03, run identity, RNG and sampler checks. A separate
resume-phase capsule and profile are required; accept_interruption marks the
single retry resumable without automatically starting it. Start and resume use
separate fresh scratch directories under the same approved output root.

Recovery scope: the current implementation supports only a fresh child process
on the same boot under the same immutable lease and approved profile. VM loss,
reboot, or loss of the owned supervisor's reaped result fails closed, even when a
step16 checkpoint survives. There is no approved-lease transfer or cross-runtime
budget ledger. A future implementation must bind the old run, immutable lease,
verified checkpoint and owner-loss evidence to a separately authorized new lease,
carry all prior allocated and idle wall time including the original 600-second
reserve, and require a fresh short preflight if the hardware/software profile
changes. Never infer missing elapsed time or automatically restart the SFT.

The opt-in deterministic profile uses a typed EGT-17 fit link in the existing
`single_sft` manifest evidence. Its hash must equal the EGT-17 gate in the
independently authenticated capsule. The link identifies the actual pinned
EGT-17 request, owned capacity receipt, archived authorization and lease. The
profile, source bundle, accepted EGT-07 hash, same boot, allocation start and
model/environment roots are checked before spawn and again in the child. A
link or `accepted` field is not independent approval. No such real fit decision
or live EGT-08 result is created by these CPU tests. Operators must stage and
independently approve real evidence before use.

The approved production source manifest now includes the SFT builder and fit
validator. The fourteen-file EGT-07 bundle remains unchanged. A new production
manifest is required because the SFT builder was previously outside both source
allowlists. This updates source authentication for both profiles. It does not
change the default Trainer recipe or legacy checkpoint and receipt shapes.
The alternate profile seals its digest into each SFT checkpoint and binds its
profile, fit and authorization hashes in the terminal receipt. The child
validates a resume checkpoint before loading a tokenizer or model. Historical
checkpoint validation rechecks immutable phase authorization at its issue time,
while every new start and resume still requires a currently valid authorization.

EGT-09 live execution remains closed. Its present CPU pairing helpers rely on
an injected readiness guard and have no reviewed production constructor or
verifier. A future trusted owner must bind EGT-08 completion and capsule to an
active lease, both arms to the same effective raw GPU profile, and immutable
prompt, shot and custodian evidence. No caller-supplied model or readiness flag
is accepted as that proof.

The supervisor now atomically publishes a verified terminal receipt bound to its
request and lease before recording completion. Its changed source requires a
new independently approved production bundle. Earlier runs without the
persisted receipt do not satisfy the EGT-09 archive contract. No old receipt
is reconstructed or treated as new evidence.
