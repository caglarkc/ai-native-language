# EGT-17 proof guard (CPU only)

Issue #138. This pure gate consumes independently authenticated hashes of the
actual EGT-07 continuous/split/resume receipts and external acceptance record,
compares the three with the existing preflight comparator, binds the same run,
lease, manifest, source bundle, model index and observed profile, and invokes
existing bundle and lease checks. It starts no process and is not authorization.
Mocks do not establish receipt origin. Approval hashes must come from an
independent trusted operator, not from the process being checked. The model
index hash is not full model-weight verification; a future worker must verify
all indexed model bytes and its own source using an independently pinned bundle.

A separately reviewed launcher/worker still must verify phase authorization and
current hardware, enforce the owned watchdog and continuous resource checks,
load frozen native BF16 from verified local files, run one bounded fixed integer
prompt greedily with at most 384 new tokens, collect only timings/count/peak,
never decode/log text, and bind observations to this proof. It must fail closed
before child creation and prove output provenance. No GPU or model was run here.
CPU: python3 -B -m unittest discover -s experiments/egitim/egt17_runtime -v
