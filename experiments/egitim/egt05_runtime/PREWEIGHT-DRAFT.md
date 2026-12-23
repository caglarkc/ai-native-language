# Weight-free candidate probe (CPU draft)

This draft is not a production admission path. Candidate plan and phase bindings are under review; no weight download, training,
or GPU allocation is authorized by this command. A separately approved immutable
JSON and exact SHA are required before any future live attempt.

```
CUBLAS_WORKSPACE_CONFIG=:4096:8 python -I -B diagnostic_operator.py preweight \
  --authorization /absolute/path/to/approved.json \
  --authorization-sha APPROVED_SHA256 --output /absolute/runtime/proof.json
```

Run in the owned runtime directory with the pinned environment. The command
checks an empty model directory, the exact source bundle, lock, lease, allocation
and candidate snapshot, then probes native BF16 and small deterministic CUDA
matmul and MATH SDPA. It publishes a proof atomically and prints its SHA256 only.
Never start an external downloader on this draft: independent review, resource
accounting of the source tree, bounded probe supervision, and review of proof binding
at operator and direct phase admission remain open. Mock tests are not GPU proof.
The 30-minute diagnostic allocation and 90-second closing reserve remain in force.

The `runtime_label` is an externally observed Colab UI value bound in the
authorization; the probe does not independently measure it. CUDA toolkit 12.8
and GPU compute capability 12.0 are distinct fields. Server Edition is only a
conditional exact-name candidate. NVIDIA documented DC-48Q and DC-96Q vGPU types
are not observed Colab names and are not accepted here.

References: [Google Cloud GPU models](https://docs.cloud.google.com/compute/docs/gpus#nvidia-rtx-pro-6000-gpus),
[NVIDIA CUDA GPUs](https://developer.nvidia.com/cuda/gpus),
[NVIDIA A100](https://www.nvidia.com/en-us/data-center/a100/), and
[NVIDIA vGPU types](https://docs.nvidia.com/vgpu/latest/grid-vgpu-user-guide/virtual-gpu-types-grid-reference.html).
