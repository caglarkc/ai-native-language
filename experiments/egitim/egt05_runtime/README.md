# EGT-05/07 staged Colab guard

This is a runnable CPU-only input gate, not a notebook or completed EGT-05/07. Nothing runs on import, makes a network request,
connects a runtime, downloads weights or creates an adapter.

Manager supplies a separately approved local JSON manifest and its externally
verified SHA-256. Each evidence and input entry has {path, sha256}. Evidence
keys: egt00, egt01, egt02, egt03, egt04, egt06, egt18, f00; single_sft also
requires egt07 and egt17. Inputs: code, dataset, tokenizer, environment. Resource
keys: elapsed_seconds (includes prior 600-second reserve), planned_seconds,
project_disk_bytes, free_disk_bytes, new_spend=false. schema=1, mode is
synthetic_preflight or single_sft, and run_id is alphanumeric/underscore/hyphen.

In an already authorized, manager-controlled Colab runtime, after independent
approval and preparing the local manifest:

```sh
python experiments/egitim/egt05_runtime/guard.py --manifest MANIFEST \\
  --manifest-sha256 APPROVED_SHA256 --mode synthetic_preflight
```

This is a fingerprint and budget-shape check, not evidence authentication,
permission to download, proof of balance, GPU fit, or a resource decision.
After separate resource permission, the optional --verify-existing-model DIR
--lock requirements.lock verifies local EGT-03 profile and all model shards. It
does not download files. Disk values must come from a fresh measurement.

Still needed before running: trusted evidence verification, Colab resource and
runtime ownership, independent review and actual validation of the synthetic
Trainer/gradient, VRAM, checkpoint and fresh-process parity paths. A one-run SFT
ledger and final save remain unimplemented. No execution command is supplied. EGT-02/18, EGT-07 and
EGT-17 remain open. Qwen and model evaluation are out of scope.

The gradient_probe.make_callback() helper is real Trainer callback
instrumentation, but has only mock tests: it is not a synthetic preflight
runner. It checks frozen gradients and finite LoRA gradients. In the registered four-step
warmup, the first optimizer call has LR zero and must change no adapter tensor;
the first effective update (call two) must change LoRA B, and the next backward
and effective update (call three) must demonstrate LoRA A. No-warmup unit tests
exercise the alternate witness ordering without changing the registered recipe. Real training,
throughput, VRAM, resume and sampler proof remain unverified.

checkpoint_bridge stages actual Trainer-format files plus an explicit dataset
hash/order/cursor sampler.json into the EGT-03 verified publisher; it never
unpickles those files. Its CPU test uses fake bytes only. Trainer sampling and
fresh-process continuation must still be wired and proven; an asserted sampler
manifest is not evidence that Trainer used that order.

synthetic_builder.build is an explicit manager-callable Trainer constructor for
2-8 synthetic updates on an already authorized local BF16 profile. It checks
manifest fingerprints and the complete local model/profile first and creates
an ordered 2048-token synthetic dataset with a final partial accumulation group.
The constructor itself does not call train(). Do not invoke this constructor until the user gates and
independent review are complete. Trainer callback, restart, telemetry, and
checkpoint parity are untested on an actual model; no launch command is provided.

synthetic_snapshot derives the declared deterministic ID order, verifies Trainer
global_step, derives the partial-batch cursor and uses the EGT-03 publisher.
It validates files before returning a resume path but never deserializes pickle
or invokes Trainer resume. Real fresh-process parity and callback state across
interruption are not implemented or proven.

preflight.run_phase contains explicit manager-invoked continuous, split-first,
and fresh-process resume training calls for a fixed four-update synthetic
configuration. It claims each phase once, stores probe evidence and verifies a
published checkpoint before resume. compare checks sample order and exact adapter,
optimizer, scheduler, RNG and fixed-logit digests. These paths have NOT been run
on a real model, Trainer or GPU; mock tests cannot prove parity, fit or runtime.
No command is supplied until independent review and EGT-02/06/18/F00 approval.
Phase claims must use one persistent trusted root per run; they do not establish
a global account-level lock. Interrupted claims require manager investigation.

Runtime safety prerequisites (not a user grant): one manager-approved immutable
lease per synthetic run records run ID, manifest SHA, wall/boot clock starts,
historic reserve (at least 600 seconds), absolute wall expiry and exact absolute
project-owned runtime, model, isolated environment and cache roots. Runtime
must use that environment. Clock rollback or host reboot fails closed. Each phase
requires a separately fingerprinted manager authorization no older than five
minutes with the freshly observed GPU name and total bytes. Account/CU approval
remains manual and is not inferred by this code.

Parent and worker both verify the approved bundle file list and every source hash.
All source code must be loaded from a manager-controlled immutable tree within
the measured runtime root; a manifest check cannot protect against an adversary
who can mutate the executing process after verification. The bootstrap code and
bundle SHA require independent verification before import.

Fresh statvfs and project-owned root accounting run before every phase and at
training step boundaries. A minimum 4 GiB checkpoint/recovery reservation is
required, subject to the existing 48 GiB project cap and 56 GiB free condition.
The manager must include all owned caches, environment, weights and outputs in
the four roots. Symlinks, hardlinks and unknown special files fail closed.
Each phase has an exclusive claim and an external watchdog terminating only its
own child process group before the approved deadline. GPU runtime allocation,
idle after child exit, service disconnects or uninterruptible host failures
remain the manager's responsibility; no purchase or runtime shutdown occurs.
Synthetic checkpoints save every two updates, retaining at most two internal
Trainer checkpoints; the separately published checkpoint is preserved.

Each fresh phase approval includes a canonical profile: GPU name and total
VRAM, compute capability, driver, torch and CUDA versions, Python version,
operator-attested published Colab runtime label, OS-release file hash and EGT-03
lock hash. The worker independently observes every field except the label. Split
resume and all three parity results require identical profiles; a changed profile
requires a new approved short preflight. No GPU serial or account data is recorded.

The private run lease stores only SHA-256 of the Linux boot ID. Every check
compares the current boot digest and fails closed on change even if monotonic
uptime exceeds the earlier value. A new runtime requires a separately authorized
lease carrying the complete prior allocation ledger; no automatic cross-reboot
continuation is implemented. Same-boot fresh child restart is the only parity
candidate. Allocation family is manager-attested A100 or G4; A100 names are
checked, while G4 hardware identity is checked against the observed approved
profile without guessing its GPU model. The worker validates installed package
metadata against the lock before first importing torch.

Warmup evidence is schema 3 and records the actual optimizer learning rate on
each call. A two-call saved prefix validates zero-LR then effective B; the resumed
third call must validate effective A. A fake or missing parameter change fails.
Old schema transcripts are rejected. All tests are CPU fakes; no real Trainer,
optimizer, model, GPU or fresh-process parity is claimed by these tests.
