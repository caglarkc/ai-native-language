# EGT-07 Colab environment bootstrap

This CPU-only helper prepares the exact locked environment in one separately
authorized owned Colab allocation. It does not download model weights, run a
model, start EGT-07 phases or grant permission for another allocation. The
manager verifies the reviewed `colab_bootstrap.py` SHA-256 out of band before
execution. The 14-file EGT-07 source bundle and its SHA remain unchanged.

The root must be an owned, real immediate child of `/content`. The reviewed
repository sources are staged at `ROOT/runtime/secondary/repo`. The helper
creates a new `ROOT/environment` and its own `ROOT/bootstrap-tmp`. An existing
owned `ROOT/cache` is preserved. An existing environment or claim fails closed.
The standard venv `lib64 -> lib` link is allowed only while that fresh venv is
created. Its exact target and ownership are checked before removal. Other links,
hardlinks, special files, cross-device entries and unsafe permissions are not
accepted. No unrelated path is removed.

The scanner counts allocated or logical bytes, whichever is larger. A vanished
entry is retryable only under the owned environment or temporary tree while the
owned child is still running. The entire measurement is discarded and retried
at most four times. Root replacement, missing mutable roots, errors and churn
fail closed. Pre-, in-progress and stable final samples enforce the existing
48 GiB project cap and 56 GiB free floor. They reserve 24,505,083,892 bytes for
model files, 4 GiB for recovery and 16 MiB of temporary headroom. Environment,
cache and temporary bytes already present are counted. Samples and reserves do
not prove a hard maximum between scans.

The exact lock and metadata checker hashes are verified before any subprocess.
The fixed commands use provider CPython 3.12.16, copied venv executables,
`pip --python`, `--require-hashes`, `--only-binary :all:`, the fixed PyPI index,
`--no-compile`, a disabled pip config and isolated environment. Venv, install,
pip check and exact installed-metadata verification have 35, 390, 30 and 30
second watchdogs respectively. Each owned child starts with umask `0077`, so
new environment and pip files do not inherit a group-writable parent umask.
The fixed stdlib `EnvBuilder` omits activation scripts, which the workflow never
sources. All calls use the bound environment interpreter. This avoids copying
provider template permissions into unused scripts. The scanner's ownership and
permission rules remain unchanged. Failure stops and reaps the owned process group.
A claim prevents automatic retry. The receipt contains only measured resource
values, stage durations, exact lock, historical reserve and completion status.
No secret, account identifier or model content is recorded.

In the notebook the manager first verifies the exact helper file hash against a
separately approved fixed commit, verifies the provider Python and active
account entitlement, and measures both clocks at the original allocation
request. The following shape uses already verified variables and makes no
second allocation. It must not be run after a claim or within the 90-second
closing reserve. The historical value must include all prior allocated time.

```python
import hashlib, subprocess
helper = REPO / 'experiments/egitim/egt03/colab_bootstrap.py'
if hashlib.sha256(helper.read_bytes()).hexdigest() != APPROVED_BOOTSTRAP_SHA:
    raise ValueError('bootstrap source mismatch')
cmd = [str(PROVIDER_PYTHON), '-I', '-B', str(helper), '--root', str(R),
       '--start-wall-ns', str(START_NS), '--start-boot-ns', str(BOOT_START_NS),
       '--deadline-ns', str(START_NS + 1800 * 10**9),
       '--historic-seconds', str(HISTORIC_SECONDS), '--source-sha256', APPROVED_BOOTSTRAP_SHA]
proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, start_new_session=True)
```

The notebook owner monitors this process and the same allocation deadline,
reserves time for closure, and records the printed proof SHA only after a zero
exit and independent check. SIGINT and SIGTERM let the helper reap its owned
child. An uncatchable termination can leave a child alive, so the owner must
verify the helper and staged children are stopped or end the owned runtime
before any continuation. A bootstrap proof does not prove GPU
profile, BF16, model hashes, optimizer updates, restore or EGT-07 parity.
