# Archived EGT-07 proof candidate

This guard rechecks pinned source phase receipts with the real strict preflight
comparator and verifies the atomic step-2 checkpoint, manifest hash, identity
and sampler cursor. Model allowlist verification uses the pinned revision.

The source EGT-07 lease is an archived provenance hash. It is not the active
EGT-17 lease and no live wall, disk, profile or purchase authorization is
checked here. The accepted record is independently authenticated externally;
a hash or synthetic fixture is not evidence of human acceptance. Real EGT-07
is blocked. #143's divergence and #151/#153/#156 CPU/diagnostic artifacts
cannot by themselves satisfy this guard. No phase is launched.

The archived manifest bytes are hash-verified and shape-validated without opening
historical paths. Its run and four input hashes bind the checkpoint identity.

The archive schema contains only the primary continuous, split and resume phase
receipts. The independent acceptance must separately check the second baseline,
operator ledger and diagnostic sidecars before approving EGT-07. These three
receipts alone cannot establish that all four diagnostic phases passed. A
synthetic witness or an approval hash alone is not a live result.

The alternative deterministic profile requires its exact raw profile and digest
in the approved phases and the published checkpoint identity. Its capacity
worker selects the same deterministic settings, but CPU tests do not prove CUDA
execution. The EGT-05 source bundle stays unchanged. Archived receipts and the EGT-17
launcher must still bind the same verified bundle, so an archive from a different
source cannot silently qualify.
