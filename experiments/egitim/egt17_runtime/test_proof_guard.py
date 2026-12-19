import unittest
from unittest.mock import Mock
import proof_guard as g


class Tests(unittest.TestCase):
    def setUp(self):
        self.h = {p: str(i) * 64 for i, p in enumerate(g.PHASES, 1)}
        self.profile = {"name": "synthetic"}
        self.kw = dict(safety=Mock(), preflight=Mock(), repo_root="repo", bundle_path="bundle", bundle_sha="a"*64,
            lease_path="lease", lease_sha="b"*64, run_id="run", manifest_sha="c"*64,
            runtime_root="runtime", model_root="model", model_index="index", profile=self.profile,
            approval_path="approval", approval_sha="d"*64, phase_paths={p:p for p in g.PHASES},
            phase_hashes=self.h, phase_seconds=60, predicted_bytes=4*1024**3)
        s = self.kw["safety"]
        s.profile_digest.return_value = "e"*64
        s._sha.return_value = g.MODEL_INDEX
        s.check_lease.return_value = {"free_bytes": 56*1024**3}
        self.approval = {"schema":1, "decision":"accepted", "run_id":"run", "manifest_sha256":"c"*64,
            "lease_sha256":"b"*64, "bundle_sha256":"a"*64, "profile_sha256":"e"*64,
            "model_sha256":g.MODEL_INDEX, "phase_sha256":self.h}
        self.phase = {k:self.approval[k] for k in ("run_id", "manifest_sha256", "lease_sha256", "bundle_sha256", "profile_sha256")}
        s._read_json.side_effect = lambda path, digest: self.approval if path == "approval" else dict(self.phase, phase=path)
        self.kw["preflight"].compare.return_value = {"result":"parity_pass"}

    def test_bound_proof(self):
        result = g.verify(**self.kw)
        self.assertEqual(result["eg07_parity_sha256"], "d"*64)
        self.assertEqual(result["phase_sha256"], self.h)
        self.kw["preflight"].compare.assert_called_once()
        self.kw["safety"].check_lease.assert_called_once()

    def test_denial(self):
        self.approval["decision"] = "pending"
        with self.assertRaises(ValueError): g.verify(**self.kw)
        self.kw["preflight"].compare.assert_not_called()

    def test_wrong_model_and_overlong(self):
        self.kw["safety"]._sha.return_value = "0"*64
        with self.assertRaises(ValueError): g.verify(**self.kw)
        self.kw["phase_seconds"] = 301
        with self.assertRaises(ValueError): g.verify(**self.kw)

    def test_bad_parity_and_lease(self):
        self.kw["preflight"].compare.return_value = {"result":"fail"}
        with self.assertRaises(ValueError): g.verify(**self.kw)
        self.kw["safety"].check_lease.side_effect = ValueError("lease")
        with self.assertRaises(ValueError): g.verify(**self.kw)

if __name__ == "__main__": unittest.main()
