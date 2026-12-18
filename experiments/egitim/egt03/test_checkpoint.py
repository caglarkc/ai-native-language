import tempfile
import unittest
from pathlib import Path
import checkpoint as c

class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "source"
        self.src.mkdir()
        for n in c.REQUIRED: (self.src / n).write_text(n)
        self.ident = {"run": "one", **{k: "a" * 64 for k in c.IDENTITY - {"run"}}}

    def test_publish_verify_and_immutable(self):
        dest = self.root / "checkpoint-1"
        c.publish(self.src, dest, self.ident)
        c.verify(dest, self.ident)
        with self.assertRaises(ValueError): c.publish(self.src, dest, self.ident)
        c.verify(dest, self.ident)

    def test_corrupt_missing_extra_identity(self):
        dest = self.root / "checkpoint-1"
        c.publish(self.src, dest, self.ident)
        with self.assertRaises(ValueError): c.verify(dest, {**self.ident, "dataset": "b" * 64})
        (dest / "unexpected").touch()
        with self.assertRaises(ValueError): c.verify(dest, self.ident)
        (dest / "unexpected").unlink()
        (dest / "optimizer.pt").write_text("corrupt")
        with self.assertRaises(ValueError): c.verify(dest, self.ident)
        (dest / "optimizer.pt").unlink()
        with self.assertRaises(ValueError): c.verify(dest, self.ident)

    def test_incomplete_and_symlink(self):
        (self.src / "optimizer.pt").unlink()
        (self.src / "optimizer.pt").symlink_to(self.src / "scheduler.pt")
        with self.assertRaises(ValueError): c.publish(self.src, self.root / "cp", self.ident)
        self.assertFalse((self.root / "cp").exists())

    def test_interruption_preserves_old(self):
        old = self.root / "cp1"
        c.publish(self.src, old, self.ident)
        (self.src / "rng_state.pth").unlink()
        with self.assertRaises(ValueError): c.publish(self.src, self.root / "cp2", self.ident)
        c.verify(old, self.ident)
        self.assertFalse((self.root / "cp2").exists())

if __name__ == "__main__": unittest.main()
