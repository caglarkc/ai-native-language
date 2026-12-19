import tempfile
import unittest
from pathlib import Path
import checkpoint_bridge as bridge

class TestBridge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "trainer"
        self.source.mkdir()
        for name in bridge.TRAINER_FILES: (self.source / name).write_text(name)
        self.identity = {"run":"demo", **{k:"a"*64 for k in ("dataset","model","tokenizer","environment","code")}}
        self.sampler = {"schema":1,"dataset_sha256":"a"*64,"seed":3407,"epoch":0,
                        "order":["synthetic-0","synthetic-1"],"next_index":1}

    def test_publish_then_verify(self):
        dest = self.root / "checkpoint-1"
        bridge.publish(self.source, dest, self.identity, self.sampler)
        bridge.verify_published(dest, self.identity)

    def test_missing_and_invalid_sampler_rejected(self):
        self.sampler["order"] = ["same","same"]
        with self.assertRaises(ValueError):
            bridge.publish(self.source, self.root / "bad", self.identity, self.sampler)
        self.sampler["order"] = ["a","b"]
        (self.source / "optimizer.pt").unlink()
        with self.assertRaises(ValueError):
            bridge.publish(self.source, self.root / "bad", self.identity, self.sampler)
        self.assertFalse((self.root / "bad").exists())

if __name__ == "__main__": unittest.main()
