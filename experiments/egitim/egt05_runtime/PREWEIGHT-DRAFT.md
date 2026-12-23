# Weight-free candidate probe (CPU draft)

This draft is not a production admission path. Candidate plan and phase bindings are under review; no weight download, training,
or GPU allocation is authorized by this command. A separately approved immutable
JSON and exact SHA are required before any future live attempt.

```
cd /absolute/runtime
CUBLAS_WORKSPACE_CONFIG=:4096:8 /absolute/approved-env/bin/python -I -B /absolute/runtime/secondary/repo/experiments/egitim/egt05_runtime/diagnostic_operator.py preweight \
  --authorization /absolute/path/to/approved.json \
  --authorization-sha APPROVED_SHA256 --output /absolute/runtime/proof.json
```

Run in the owned runtime directory with the pinned environment. The command
uses the exact approved environment interpreter and the pinned script inside the
measured nested repository; replace the example absolute paths with the approved
lease and authorization paths.
The command
checks an empty model directory, the exact source bundle, lock, lease, allocation
and candidate snapshot. The source must be inside the measured runtime on the same
filesystem. Its owned child probes native BF16 and small deterministic CUDA matmul
and MATH SDPA under a maximum 60-second watchdog. Only the parent publishes a proof
atomically after validating the clean child result; it prints the proof SHA256 only.
Never start an external downloader until the exact candidate receives independent
review and a separate live authorization; any future downloader must first verify
the pinned proof and approved plan. Mock tests are not GPU proof.
The 30-minute diagnostic allocation and 90-second closing reserve remain in force.

The `runtime_label` is an externally observed Colab UI value bound in the
authorization; the probe does not independently measure it. CUDA toolkit 12.8
and GPU compute capability 12.0 are distinct fields. Server Edition is only a
conditional exact-name candidate. NVIDIA documented DC-48Q and DC-96Q vGPU types
are not observed Colab names. Only the exact DC-48Q candidate name is accepted
conditionally in the 48 GiB class; DC-96Q is not accepted.

References: [Google Cloud GPU models](https://docs.cloud.google.com/compute/docs/gpus#nvidia-rtx-pro-6000-gpus),
[NVIDIA CUDA GPUs](https://developer.nvidia.com/cuda/gpus),
[NVIDIA A100](https://www.nvidia.com/en-us/data-center/a100/), and
[NVIDIA vGPU types](https://docs.nvidia.com/vgpu/latest/grid-vgpu-user-guide/virtual-gpu-types-grid-reference.html).
