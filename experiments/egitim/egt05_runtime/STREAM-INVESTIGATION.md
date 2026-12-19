# EGT-07 split stream investigation

The real continuous phase returned a result; split saved Trainer step 2 and
then exited without publishing its checkpoint or phase result. Worker stderr
was discarded, so the precise failure is unknown. Accelerate loader lookahead
is a hypothesis, not an observed live traceback.

The CPU reproducer exercises pinned Transformers Trainer and Accelerate with a
small local torch model, no CUDA or downloads. It compares values emitted by the
old collator location to values admitted into training_step. It checks the
actual split, full and resumed sample sequences and the final partial gradient
accumulation group. Results are CI evidence only if this exact commit passes.

The change passes metadata alongside tensors and removes it before the model;
seen IDs record training_step consumption rather than collator invocation.
Schedule, seed, masks, checkpoint cadence and phase claims are unchanged. This
does not prove live restore parity or authorize another GPU run.

A bounded allowlist stage is emitted by the worker on caught failure; the parent
never displays raw stderr. Unknown or malformed markers remain unknown. A stage
is diagnostic, not proof of root cause, receipt publication or GPU success.

The CPU test also publishes an actual tiny locally initialized PEFT Trainer
checkpoint through synthetic_snapshot.publish, verifies the commit manifest and
sampler cursor, and resumes a new Trainer from the published checkpoint in the
same Python process. This is neither fresh-process nor GPU restore proof.

After independent acceptance of evidence PR #134 and all remaining gates, the
user authorized one existing-entitlement synthetic *code revalidation* allocation
of at most 30 minutes. Carry at least 1960 seconds of prior allocation reserve
and close the owned runtime before its deadline. A new failure or resource/profile
mismatch stops the attempt; no new runtime or environment fallback follows.
EGT-17 and EGT-08 remain open until actual EGT-07 passes and their own gates pass.
