# EGT-07 optional hash-only diagnostics

Opt-in `diagnostic=True` adds a separate receipt for synthetic phases. Default receipts and strict comparison stay unchanged. The recorder hashes trainable adapter, guarded gradient values, optimizer, scheduler and CPU Torch/Python/NumPy RNG; CUDA RNG is read only when already initialized. Hashing adds time and synchronization: diagnostic timings are not EGT-17 fit/ETA evidence. It does not run inference. Publication records verified manifest and role file hashes, distinct from live semantic state hashes. Resume records bind prior receipt and checkpoint identity; no paths or tensor/RNG contents are emitted.

Pinned CPU fixture checks observer on/off against independent processes and actual hook points. It does not prove CUDA, A100, live model parity or authorize a new run. Any new GPU measurement needs separate user approval and reviewed bundle/lease.
