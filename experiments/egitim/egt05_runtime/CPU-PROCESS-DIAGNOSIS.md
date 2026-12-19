# Fresh-process CPU fixture

Four separate local CPU worker processes: two complete baselines must have the
same ordered stream and exact checkpoint-boundary/final state before split is
allowed. Split publishes and verifies step 2, and resume verifies it in a new
process before proceeding. Exact adapter, optimizer, scheduler, CPU torch,
Python and NumPy RNG plus fixed tiny-model logits and 15=8+7 sample order are
compared. Tiny LoRA dropout is 0.05. No CUDA or pretrained model is used.

This is a synthetic CPU fixture, not live #147 instrumentation. It does not
record initial or first-backward gradient tensor hashes, CUDA RNG, BF16 model,
live-profile identity, resource lease or GPU process receipts. It does not
establish the live failure cause or authorize another GPU allocation.
