import copy
import unittest
import sys
import preflight
import synthetic_snapshot
import synthetic_builder
import runtime_safety

def probe(count):
    updates=[]
    for i in range(count):
        updates.append({"update":i+1, "learning_rate":0.0001*i/4,
                        "nonzero_gradient_elements":{"A":int(i>=2),"B":1},
                        "changed_tensors":{"A":int(i>=2),"B":int(i>=1)}})
    return {"schema":3,"kind":"synthetic_gradient_probe","warmup_steps":4,"total_steps":4,"updates":updates}

class TestPreflight(unittest.TestCase):
    def test_failure_stage_is_strict_and_redacted(self):
        self.assertEqual(preflight._diagnostic_stage(b"private data\\nEGT07_STAGE=training\\n"), "training")
        for value in (b"", b"EGT07_STAGE=private\\n", b"EGT07_STAGE=training EXTRA\\n",
                      b"EGT07_STAGE=training\\nprivate path\\n", b"\\xff"):
            with self.subTest(value=value):
                self.assertEqual(preflight._diagnostic_stage(value), "unknown")
        with self.assertRaisesRegex(RuntimeError, "stage: training") as error:
            preflight._watch([sys.executable, "-c", "import sys; sys.stderr.write('secret-path\\\\nEGT07_STAGE=training\\\\n'); sys.exit(1)"], b"", 5, {})
        self.assertNotIn("secret-path", str(error.exception))

    def test_watchdog_kills_only_own_benign_child(self):
        with self.assertRaises(TimeoutError):
            preflight._watch([sys.executable, "-c", "import time; time.sleep(10)"], b"", 0.2, {})

    def test_synthetic_dataset_spec_and_order(self):
        rows = synthetic_builder.synthetic_rows(4)
        self.assertEqual([r["metadata"]["synthetic_id"] for r in rows], synthetic_snapshot.stream_order(4))
        self.assertEqual(len(rows[0]["input_ids"]), 2048)

    def test_compare_rejects_mismatch(self):
        ids = synthetic_snapshot.stream_order(4)
        profile = {"gpu_name":"A100","gpu_total_bytes":123,"compute_capability":[8,0],
                   "driver_version":"1","allocation_family":"A100","torch_version":"2","cuda_version":"12.8",
                   "python_version":"3.12.13","runtime_label":"2026.07",
                   "os_release_sha256":"a"*64,"lock_sha256":"b"*64}
        shared = {"run_id":"one","manifest_sha256":"a"*64,"lease_sha256":"c"*64,"bundle_sha256":"d"*64,
                  "profile":profile,"profile_sha256":runtime_safety.profile_digest(profile)}
        keys = ("adapter_sha256","optimizer_sha256","scheduler_sha256",
                "cpu_rng_sha256","cuda_rng_sha256","logits_sha256")
        continuous = {**shared,"phase":"continuous","global_step":4,"pid":10,"sample_ids":ids,
                      "probe":probe(4), **{k:"b"*64 for k in keys}}
        first = {**shared,"phase":"split_first","global_step":2,"pid":11,
                 "sample_ids":ids[:8],"probe":probe(2)}
        resumed = {**shared,"phase":"resume","global_step":4,"pid":12,
                   "sample_ids":ids[8:],"probe":probe(4), **{k:"b"*64 for k in keys}}
        self.assertEqual(preflight.compare(continuous, first, resumed)["result"], "parity_pass")
        altered = copy.deepcopy(resumed)
        altered["optimizer_sha256"] = "c"*64
        with self.assertRaises(ValueError): preflight.compare(continuous, first, altered)
        altered = copy.deepcopy(resumed)
        altered["profile"]["driver_version"] = "different"
        altered["profile_sha256"] = runtime_safety.profile_digest(altered["profile"])
        with self.assertRaises(ValueError): preflight.compare(continuous, first, altered)
        altered = copy.deepcopy(resumed)
        altered["pid"] = first["pid"]
        with self.assertRaises(ValueError): preflight.compare(continuous, first, altered)

if __name__ == "__main__": unittest.main()
