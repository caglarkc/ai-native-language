import hashlib
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import runtime_safety as safety

class TestRuntimeSafety(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.roots = {}
        for key in ("runtime","model","environment","cache"):
            p = self.root / key
            p.mkdir()
            self.roots[key] = str(p)
        self.lease = {"schema":1,"run_id":"run","manifest_sha256":"a"*64,
                      "wall_start_ns":10*10**9,"boot_start_ns":50*10**9,
                      "historic_ns":600*10**9,
                      "deadline_wall_ns":(10+71400)*10**9,"roots":self.roots,"boot_id_sha256":"a"*64}
        self.path = self.root / "lease.json"

    def check(self, lease=None, **kw):
        self.path.write_text(json.dumps(self.lease if lease is None else lease))
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        defaults = {"now_wall_ns":20*10**9, "now_boot_ns":60*10**9, "now_boot_identity":"a"*64}
        defaults.update(kw)
        fake = types.SimpleNamespace(f_bavail=100*1024**3, f_frsize=1)
        with patch.object(safety.os, "statvfs", return_value=fake):
            return safety.check_lease(self.path,digest,"run","a"*64,self.roots["runtime"],
                                      self.roots["model"],10,safety.MIN_RESERVE,**defaults)

    def test_wall_idle_and_clock_fail_closed(self):
        self.assertEqual(self.check()["elapsed_ns"],610*10**9)
        with self.assertRaises(ValueError): self.check(now_wall_ns=9*10**9)
        with self.assertRaises(ValueError): self.check(now_boot_ns=49*10**9)
        with self.assertRaises(ValueError): self.check(now_boot_ns=100*10**9, now_boot_identity="b"*64)
        with self.assertRaises(ValueError): self.check(now_wall_ns=(10+71401)*10**9)

    def test_symlink_and_predicted_budget(self):
        p = Path(self.roots["runtime"]) / "x"
        p.symlink_to(self.path)
        with self.assertRaises(ValueError): self.check()
        p.unlink()
        with patch.object(safety.os, "statvfs", return_value=types.SimpleNamespace(f_bavail=100*1024**3,f_frsize=1)):
            self.path.write_text(json.dumps(self.lease))
            with self.assertRaises(ValueError):
                safety.check_lease(self.path,hashlib.sha256(self.path.read_bytes()).hexdigest(),
                    "run","a"*64,self.roots["runtime"],self.roots["model"],10,safety.DISK_CAP,
                    now_wall_ns=20*10**9,now_boot_ns=60*10**9,now_boot_identity="a"*64)

    def test_fresh_authorization(self):
        profile={"gpu_name":"A100","gpu_total_bytes":123,"compute_capability":[8,0],
                 "driver_version":"1","allocation_family":"A100","torch_version":"2","cuda_version":"12.8",
                 "python_version":"3.12.13","runtime_label":"2026.07",
                 "os_release_sha256":"a"*64,"lock_sha256":"b"*64}
        doc={"schema":1,"run_id":"run","phase":"continuous","issued_ns":10,
             "expires_ns":20,"profile":profile}
        self.path.write_text(json.dumps(doc))
        digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        safety.check_authorization(self.path,digest,"run","continuous",now_ns=15)
        with self.assertRaises(ValueError):
            safety.check_authorization(self.path,digest,"run","continuous",now_ns=21)

    def test_bundle_integrity(self):
        repo=self.root/"repo"
        repo.mkdir()
        files={}
        for name in safety.SOURCE_FILES:
            p=repo/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(name)
            files[name]=hashlib.sha256(p.read_bytes()).hexdigest()
        self.path.write_text(json.dumps({"schema":1,"files":files}))
        digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        safety.verify_bundle(repo,self.path,digest)
        (repo/safety.SOURCE_FILES[0]).write_text("changed")
        with self.assertRaises(ValueError): safety.verify_bundle(repo,self.path,digest)

if __name__ == "__main__": unittest.main()
