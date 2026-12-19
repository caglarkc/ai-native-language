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
