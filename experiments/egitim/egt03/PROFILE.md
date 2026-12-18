# EGT-03 profile and outstanding gates

Candidate only: Colab 2026.07, Python 3.12.13, Linux x86_64, torch 2.8.0+cu128.
Official cu128 cp312 wheel SHA-256:
4354fc05bb79b208d6995a04ca1ceef6a9547b1c4334435574353d381c55087c.
Its wheel metadata SHA-256:
aad6db3dd1aeb1e9a59ab1143a372adba214646e6e8eb91c9e594d25b34c858c.
Source: https://download.pytorch.org/whl/cu128/torch/

Full transitive resolution, platform-specific hashes, live runtime/driver and GPU
compatibility are not verified. This document is not an install lock or permission
to start a runtime. Do not install or train from this partial profile.
The checkpoint helper verifies complete files and immutable publication, but does
not implement Trainer integration or prove optimizer/sampler restore. Never load
untrusted pickle. Real optimizer, gradient, restart and order parity remain EGT-07.

Model revision: https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407/tree/04d8a90549d23fc6bd7f642064003592df51e9b3
Small file hashes and LFS object IDs are pinned in model_files.py; actual shard
bytes have not been downloaded or verified. The exact index-to-shard relationship
must be verified on actual authorized files before model loading.

Atomic rename and fsync are local filesystem operations; remote or mounted Drive
power-loss durability is not established. A parent fsync error after rename
raises PublicationUncertain and requires inspection, never automatic replacement.
