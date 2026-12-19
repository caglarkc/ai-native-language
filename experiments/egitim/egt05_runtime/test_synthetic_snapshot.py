import json
import tempfile
import unittest
from pathlib import Path
import checkpoint_bridge
import synthetic_snapshot as s

class TestSnapshot(unittest.TestCase):
    def test_partial_cursor(self):
        self.assertEqual(s.sampler(2, 1)["next_index"], 4)
        self.assertEqual(s.sampler(2, 2)["next_index"], 7)
        with self.assertRaises(ValueError): s.sampler(2, 3)

    def test_published_resume_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "trainer"
            source.mkdir()
            for name in checkpoint_bridge.TRAINER_FILES:
                (source / name).write_text("{}" if name == "trainer_state.json" else name)
            (source / "trainer_state.json").write_text(json.dumps({"global_step":1}))
            identity = {"run":"synth", **{k:"a"*64 for k in ("model","tokenizer","environment","code")},
                        "dataset":s.dataset_hash(2)}
            target = root / "checkpoint-1"
            s.publish(source, target, identity, 2, 1)
            self.assertEqual(s.verify_resume(target, identity, 2)["next_index"], 4)
            with self.assertRaises(ValueError): s.verify_resume(target, identity, 3)

if __name__ == "__main__": unittest.main()
