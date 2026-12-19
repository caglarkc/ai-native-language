# EGT-17 CPU preparation only

This is a pure, non-authorizing receipt format and ETA arithmetic slice. It
cannot start a process, access weights, run a model, check a lease, verify EGT-07
parity, attest a profile or prove any resource approval. A 64-character hash is
only a well-formed identifier; callers must verify underlying bytes and
independent acceptance. Receipt has no field for prompts or generated text.

The receipt describes one *future* synthetic greedy generation observation
with a fixed max_new_tokens=384. A shorter actual token count is recorded if
generation stops early. Time values are seconds and memory is bytes; reload and
initial load are separate. The ETA takes separately sourced download, training
and generation rates and caller-approved overhead/safety factor. Rates from a
single synthetic case do not prove EGT-09 throughput or total demo feasibility.

Before any live EGT-17 measurement, an independently reviewed runner must
verify actual EGT-07 parity receipts and trusted bundle/model/profile identity,
then apply the existing approved lease, measured disk and owned watchdog before
process creation. A safe reviewed fixed synthetic input, no text output,
native BF16 and approved same GPU profile remain required. Record actual
measurements and acceptance separately; no live evidence exists in this PR.

CPU test command (not a model run):
`python -B -m unittest discover -s experiments/egitim/egt17_runtime -v`

The disk projection requires a fresh owned-size/free-space measurement and
accounts for future growth plus at least 4 GiB reserve against 48 GiB owned
and 56 GiB free. It is arithmetic, not a resource authorization or monitor.
