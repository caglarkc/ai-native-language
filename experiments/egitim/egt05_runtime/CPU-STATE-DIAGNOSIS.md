# CPU checkpoint state diagnosis

Live earliest observed strict discrepancy was at first backward before the first
optimizer call: B nonzero gradient counts were 7208914 continuous and 7208912
split. No prefix tensor SHA or CUDA kernel cause was established. Terminal
order, scheduler and CPU/CUDA RNG matched; adapter, optimizer and logits did
not. This diagnostic does not authorize another GPU run.

This CPU-only test compares SHA fingerprints for locally initialized PEFT
adapter, real Trainer optimizer and scheduler, torch CPU, Python and NumPy RNG
at continuous and split step 2 before save, and on resume at step begin before
the next training step. It also compares final states. It exercises an actual
atomic published and verified checkpoint and 8+7 sample order. Comparisons are
observations, not tolerances or live success. Runs use separate Trainer objects
in the same process, not fresh-process proof. CPU evidence cannot establish a
CUDA cause. Differing behavior or deterministic GPU configuration requires a
separate operator decision.
