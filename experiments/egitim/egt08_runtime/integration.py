"""CPU-only integration boundary for exact EGT-01 data and #94 source bundle.

A production worker is intentionally unavailable until the synthetic-only #94
watchdog has a reviewed single-SFT entrypoint and full checkpoint integration.
"""
from pathlib import Path

class IntegrationUnavailable(RuntimeError): pass

def prepare_data(rows, tokenizer, harness, sft, revision):
    if not isinstance(rows, list) or len(rows) != 144:
        raise ValueError("EGT-01 dataset size")
    train, dev = [], []
    for row in rows:
        if row.get("split") == "train":
            train.append(harness.encode_training(tokenizer, harness.training_example(row, revision)))
        elif row.get("split") == "dev":
            dev.append(harness.encode_training(tokenizer, harness.dev_example(row, revision)))
        else:
            raise ValueError("invalid split")
    if len(train) != 128 or len(dev) != 16:
        raise ValueError("EGT-01 split counts")
    # Re-renders every token and checks exact manifest/provenance/uniqueness.
    sft.validate_dataset(train, dev, tokenizer)
    return train, dev

def validate_prerequisites(repo_root, bundle_path, bundle_sha, capsule, capsule_sha,
                           run_id, identity, gates, runtime_safety, checkpoint_gate):
    root = Path(repo_root)
    if not root.is_absolute() or root.resolve() != root or not root.is_dir():
        raise ValueError("invalid repository root")
    # These modules must be loaded by the trusted operator from the exact reviewed
    # bundle; these checks do not authenticate already-imported Python objects.
    runtime_safety.verify_bundle(root, bundle_path, bundle_sha)
    checkpoint_gate.approved_capsule(capsule, capsule_sha, run_id, identity, gates)
    for path in ("experiments/egitim/egt03/checkpoint.py", "experiments/egitim/egt04_05/sft.py",
                 "experiments/egitim/egt04_05/harness.py", "experiments/egitim/egt05_runtime/runtime_safety.py",
                 "experiments/egitim/egt05_runtime/preflight.py"):
        if not (root/path).is_file(): raise ValueError("missing dependency: " + path)
    return True

def start_production(*args, **kwargs):
    # #94 _run_phase and worker are synthetic-only (15 samples, four updates).
    # They cannot safely be substituted for the 128-example production Trainer.
    raise IntegrationUnavailable("reviewed EGT-08 watchdog worker and checkpoint bridge absent")
