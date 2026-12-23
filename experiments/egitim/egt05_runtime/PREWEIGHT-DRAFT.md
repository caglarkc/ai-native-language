# Weight-free candidate probe (CPU draft)

This draft is not a production admission path. The existing plan and phase
validators continue to reject alternate hardware; no weight download, training,
or GPU allocation is authorized by this command. A separately approved immutable
JSON and exact SHA are required before any future live attempt.

```
CUBLAS_WORKSPACE_CONFIG=:4096:8 python -I diagnostic_operator.py preweight \\
  --authorization /absolute/path/to/approved.json \\
  --authorization-sha APPROVED_SHA256 --output /absolute/runtime/proof.json
```

Run in the owned runtime directory with the pinned environment. The command
checks an empty model directory, the exact source bundle, lock, lease, allocation
and candidate snapshot, then probes native BF16 and small deterministic CUDA
matmul and MATH SDPA. It publishes a proof atomically and prints its SHA256 only.
Never start an external downloader on this draft: independent review, resource
accounting of the source tree, bounded probe supervision, and exact proof binding
at operator and direct phase admission remain open. Mock tests are not GPU proof.
The 30-minute diagnostic allocation and 90-second closing reserve remain in force.
