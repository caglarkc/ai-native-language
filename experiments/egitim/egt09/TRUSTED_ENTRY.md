# EGT-09 trusted manager entry

`trusted_entry.open_pair` is inert until explicitly entered. It requires an
already owned offline worker, a live same-allocation lease and a separately
managed watchdog. It does not create a runtime, access the private panel, run a
verifier guest or transport hidden data. There is no Qwen or additional spending
authority in this interface. CPU fixtures do not establish real readiness.

The operator must load this module from a separately reviewed fixed checkout.
Three independent out-of-band pins are required. The EGT-08 acceptance SHA
binds the exact entry source hashes and SFT archive. A separate inference
authorization SHA pins the current phase authorization. A separate custodian
SHA pins the released public task and summary digests, approved shot manifest
and IDs, sealed EGT-02 commitment and EGT-18 manifest source. These SHA values
must come from their respective trusted owners, not from the request or from a
model response. A hash does not authenticate its own issuer.

The EGT-08 acceptance document has schema 1 and decision `accepted`. Its exact
fields are declared by `ACCEPT_KEYS`. It binds the final request, SingleRun
ledger, persisted verified terminal receipt, successful reaped supervisor
result, checkpoint-32 manifest, profile, model index and both source manifests.
Its `sources` map has exactly the repository-relative paths in `SOURCES`.
The manager checks those bytes using the Python standard library before loading
runtime modules. SFT authorization and capsule are verified at their historical
issue times with overlapping windows. Their expiry does not authorize a new
phase. The inference authorization and same exact owned lease must be current.

The custodian record has schema 1 and exactly `CUSTODY_KEYS`. Its independently
pinned digest must bind the sealed EGT-02 commitment, EGT-18 manifest SHA,
public release and summary SHA values and the two selected EGT-01 training
shots. The separately released public descriptors are validated through the
existing `batch_prepare` and `paired` contract. Model-generated outputs or a
caller-provided guard cannot establish custody. The owned fixture manifest and
canonical paired representation both hash to
`40f83c2f9dfb647e0cb3da2e2702bd4abfaf52108af18b36e6793e7a69abdc42`.

After admission, the manager rechecks the locked environment and pinned model
files, enters the EGT-07 deterministic MATH context and loads one frozen BF16
backbone with the checkpoint adapter. PEFT uses `is_trainable=False`. Its
`autocast_adapter_dtype` selection follows the checkpoint's uniform BF16 or
FP32 dtype, rather than assuming the SFT adapter dtype. Loaded adapter keys, shapes, dtypes, finite values and exact
weights are compared with the authenticated safetensors checkpoint. No
unmeasured adapter dtype is assumed. The pinned
[PEFT implementation](https://github.com/huggingface/peft/blob/v0.18.1/src/peft/peft_model.py)
provides the adapter-disable context and the explicit autocast option. The
baseline uses that context without merging and the active adapter is checked
after each generation, including exceptions.

The returned handle accepts a released task ID, rather than an arbitrary prompt.
Each ID may produce one initial baseline/SFT pair from the same frozen prompt.
Each arm receives a structured generated or failure status without exception
text. A local failure in one arm does not suppress the other. A shared resource,
profile or deadline failure makes both arms fail without another model call.
It becomes unusable when the context exits. Check-only repair, custodian file
handoff, a trusted release/acceptance owner and a live external watchdog remain
separate. Existing `file_handoff` still governs authorized verifier exchange.
No real EGT-08 terminal receipt, independent EGT-08 acceptance or independently
authenticated EGT-02 release is fabricated by this CPU preparation.

The approved checkpoint is reverified immediately before model loading and
again before the handle is returned. Model construction is internal to the
custody-bound `open_pair` context. The owned worker must stage model and
checkpoint files read-only and exclude concurrent writers while those files
are checked and loaded. Hash checks alone do not prevent a concurrent swap.
