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
