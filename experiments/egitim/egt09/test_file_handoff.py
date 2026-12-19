import hashlib
import tempfile
import unittest
import file_handoff as b
import paired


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
        self.summary = {"schema": 1, "panel_commitment": "a" * 64, "task_ids": [t["id"] for t in self.tasks]}
        self.summary_sha = b.digest(self.summary)
        self.x = b.Exchange(self.tmp.name, "run1", self.release, self.sha, self.summary, self.summary_sha)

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
        x = b.Exchange(self.tmp.name, "run1", self.release, self.sha, self.summary, self.summary_sha)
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
            b.Exchange(self.tmp.name, "run2", self.release, "0" * 64, self.summary, self.summary_sha)
        bad = dict(self.release, tasks=self.tasks[:-1])
        with self.assertRaises(ValueError):
            b.Exchange(self.tmp.name, "run2", bad, b.digest(bad), self.summary, self.summary_sha)

    def test_release_mismatch_rejected(self):
        for summary in (dict(self.summary, panel_commitment="b" * 64),
                        dict(self.summary, task_ids=self.summary["task_ids"][:-1] + ["other"])):
            with self.assertRaises(ValueError):
                b.Exchange(self.tmp.name, "other", self.release, self.sha, summary, b.digest(summary))
        with self.assertRaises(ValueError):
            b.Exchange(self.tmp.name, "other", self.release, self.sha, self.summary, "0" * 64)

    def test_full_synthetic_paired_handoff(self):
        rows = [{"id": "s1", "split": "train", "before": "a", "instruction": "b", "after": "c"},
                {"id": "s2", "split": "train", "before": "d", "instruction": "e", "after": "f"}]
        shots = paired.bind_shots(rows, ["s1", "s2"], b.digest(rows))
        class Tokenizer:
            def count_user_prompt(self, prompt): return 1
        class Generator:
            def generate(self, prompt, **kwargs): return "synthetic"
        records = []
        for i, t in enumerate(self.tasks):
            record = {"task_id": t["id"]}
            for arm in ("baseline", "sft"):
                responses = ["FAIL", "PASS"] if i == 0 else ["PASS"]
                def reply(req, path):
                    b.create(path, {"schema": 1, "request_sha256": b.digest(b.read(req)), "status": responses.pop(0)})
                def validate(response, public):
                    a = action(public)
                    a["operations"][0]["kind"] = public["kind"]
                    return a
                result = paired.evaluate(t, shots, Generator(), validate,
                    self.x.checker(t["id"], arm, reply), Tokenizer(), arm)
                self.assertEqual(result["status"], "check_pass")
                self.assertEqual(result["turns"], 2 if i == 0 else 1)
                handoff = self.x.export_checked(t["id"], arm, result["turns"] - 1)
                self.assertEqual(handoff["request"]["summary_release_sha256"], self.summary_sha)
                # Synthetic custodian owns outcome; absent result is represented false.
                record[arm] = False if i == 39 else True
            records.append(record)
        outcome = paired.summarize(records, self.summary, self.summary_sha,
            {"action_integrity": True, "safety": True, "required_tests": True})
        self.assertEqual(outcome["n"], 40)
        self.assertEqual(outcome["outcome"], "fail")


if __name__ == "__main__":
    unittest.main()
