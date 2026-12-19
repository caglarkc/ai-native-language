import hashlib
import tempfile
import unittest
import file_handoff as b


def task(i):
    source = "fn f() -> i32 { 1 }"
    return {"id": "t" + str(i), "before": source, "instruction": "replace",
            "revision": "rev", "path": "src/lib.rs", "start": 16, "end": 17,
            "kind": "replace_expr", "base_sha256": hashlib.sha256(source.encode()).hexdigest()}


def action(t):
    return {"schema_version": 1, "fixture_id": t["id"], "revision": t["revision"],
            "base_sha256": t["base_sha256"], "operations": [{"path": t["path"],
            "start": t["start"], "end": t["end"], "replacement": "2"}]}


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tasks = [task(i) for i in range(40)]
        self.release = {"schema": 1, "panel_commitment": "a" * 64, "tasks": self.tasks}
        self.sha = b.digest(self.release)
        self.x = b.Exchange(self.tmp.name, "run1", self.release, self.sha)

    def reply(self, status, wrong=False):
        def respond(req, path):
            b.create(path, {"schema": 1, "request_sha256": "0" * 64 if wrong else b.digest(b.read(req)), "status": status})
        return respond

    def test_pass_and_replay(self):
        t = self.tasks[0]
        self.assertEqual(self.x.checker(t["id"], "baseline", self.reply("PASS"))(action(t), t), ("PASS", "NOT_RUN"))
        self.assertEqual(self.x.export_checked(t["id"], "baseline", 0)["request"]["action"], action(t))
        with self.assertRaises(FileExistsError):
            self.x.export_checked(t["id"], "baseline", 0)
        x = b.Exchange(self.tmp.name, "run1", self.release, self.sha)
        with self.assertRaises(FileExistsError):
            x.checker(t["id"], "baseline", self.reply("PASS"))(action(t), t)

    def test_failure_and_single_retry(self):
        t = self.tasks[0]
        calls = [self.reply("FAIL"), self.reply("PASS")]
        check = self.x.checker(t["id"], "sft", lambda a, c: calls.pop(0)(a, c))
        self.assertEqual(check(action(t), t)[0], "FAIL")
        with self.assertRaises(ValueError):
            self.x.export_checked(t["id"], "sft", 0)
        self.assertEqual(check(action(t), t)[0], "PASS")
        self.assertEqual(self.x.export_checked(t["id"], "sft", 1)["request"]["turn"], 1)
        with self.assertRaises(ValueError):
            check(action(t), t)

    def test_bad_hash_action_and_release(self):
        t = self.tasks[0]
        with self.assertRaises(ValueError):
            self.x.checker(t["id"], "baseline", self.reply("PASS", True))(action(t), t)
        with self.assertRaises(ValueError):
            self.x.checker(t["id"], "sft", self.reply("PASS"))(action(self.tasks[1]), t)
        with self.assertRaises(ValueError):
            b.Exchange(self.tmp.name, "run2", self.release, "0" * 64)
        bad = dict(self.release, tasks=self.tasks[:-1])
        with self.assertRaises(ValueError):
            b.Exchange(self.tmp.name, "run2", bad, b.digest(bad))


if __name__ == "__main__":
    unittest.main()
