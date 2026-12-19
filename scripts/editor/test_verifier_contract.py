"""Passive EDT-05 contract checks; no guest or candidate code is executed."""
import hashlib
import gzip
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "egt18"))
from manifest import apply_manifest  # noqa: E402
from result import parse_result  # noqa: E402
from blackbox import compare_output, parse_check, make_overlay  # noqa: E402

BASE = b"pub fn add(a: u32, b: u32) -> u32 { a + b }\n"
DIGEST = "664ea0bec2539b989621b03f1d4de90080764458376093ef690c3b5157fc6796"
TOKEN = "a" * 32


def manifest():
    return {"schema_version": 1, "fixture_id": "addition-v1", "revision": "1",
            "base_sha256": DIGEST, "operations": [{"path": "src/lib.rs", "start": 36,
            "end": 41, "replacement": "b + a"}]}


def host_build(replacement):
    doc = manifest()
    doc["operations"][0]["replacement"] = replacement
    return json.dumps(doc).encode()


def bridge(raw, role="host"):
    """Fixture-only policy: host owns fixture, revision, digest, path and span."""
    if role != "host":
        raise ValueError("role")
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate")
            out[key] = value
        return out
    if len(raw) > 32768:
        raise ValueError("limit")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
    if not isinstance(obj, dict) or set(obj) != set(manifest()):
        raise ValueError("schema")
    ops = obj.get("operations")
    if not isinstance(ops, list) or len(ops) != 1 or not isinstance(ops[0], dict):
        raise ValueError("operations")
    op = ops[0]
    if set(op) != {"path", "start", "end", "replacement"} or (op["path"], op["start"], op["end"]) != ("src/lib.rs", 36, 41):
        raise ValueError("authority")
    return apply_manifest(raw, BASE, "addition-v1", "1")


class Contract(unittest.TestCase):
    def test_pinned_fixture(self):
        self.assertEqual(hashlib.sha256(BASE).hexdigest(), DIGEST)
        self.assertEqual(bridge(host_build("b + a")), BASE.replace(b"a + b", b"b + a"))

    def test_binding_and_schema_fail_closed(self):
        changes = [("schema_version", 2), ("fixture_id", "other"), ("revision", "2"),
                   ("base_sha256", "0" * 64), ("unknown", True), ("operations", [])]
        for key, value in changes:
            with self.subTest(key=key):
                doc = manifest(); doc[key] = value
                with self.assertRaises((ValueError, TypeError)):
                    bridge(json.dumps(doc).encode())
        for raw in (b"\xff", b'{"schema_version":1,"schema_version":1}', b" " * 32769):
            with self.assertRaises((ValueError, UnicodeError)):
                bridge(raw)
        with self.assertRaises(ValueError):
            bridge(json.dumps(manifest()).encode(), "model")

    def test_scope_and_single_operation(self):
        for key, value in (("path", "tests/oracle.rs"), ("start", 0), ("end", 42), ("extra", 1)):
            with self.subTest(key=key):
                doc = manifest(); doc["operations"][0][key] = value
                with self.assertRaises(ValueError):
                    bridge(json.dumps(doc).encode())
        doc = manifest(); doc["operations"].append(doc["operations"][0])
        with self.assertRaises(ValueError):
            bridge(json.dumps(doc).encode())

    def test_check_and_final_are_separate(self):
        def line(status):
            return f"EGT18_RESULT:{TOKEN}:{status}\n".encode()
        self.assertEqual(parse_check(line("PASS:NOT_RUN"), TOKEN), ("PASS", "NOT_RUN"))
        self.assertEqual(parse_check(line("FAIL:NOT_RUN"), TOKEN), ("FAIL", "NOT_RUN"))
        with self.assertRaises(ValueError):
            parse_check(line("PASS:PASS"), TOKEN)
        output = line("PASS:PASS") + f"EGT18_CASE:{TOKEN}:case:3\n".encode()
        self.assertEqual(compare_output(output, TOKEN, {"case": 3}), ("PASS", "PASS"))
        self.assertEqual(compare_output(output, TOKEN, {"case": 4}), ("PASS", "FAIL"))
        with self.assertRaises(ValueError):
            compare_output(output, TOKEN, {"other": 3})


    def test_overlay_separates_check_and_final_data(self):
        raw = host_build("b + a")
        driver = b"benign_driver_canary"
        check = gzip.decompress(make_overlay(raw, TOKEN, "addition-v1", "1", BASE, "check", ()))
        self.assertNotIn(driver, check)
        self.assertNotIn(b"input/cases", check)
        self.assertNotIn(b"input/driver.rs", check)
        final = gzip.decompress(make_overlay(raw, TOKEN, "addition-v1", "1", BASE, "final",
                                           (("case", 1, 2),), driver, hashlib.sha256(driver).hexdigest()))
        self.assertIn(driver, final)
        self.assertIn(b"input/cases", final)
        self.assertNotIn(b"host_expected_canary", final)
        with self.assertRaises(ValueError):
            make_overlay(raw, TOKEN, "addition-v1", "1", BASE, "check", (("case", 1, 2),))

    def test_terminal_mock_call_counts(self):
        # Test-only recorder; it does not execute an isolation boundary.
        def run(raw, event):
            calls = {"verifier": 0, "publish": 0}
            try:
                bridge(raw)
            except (ValueError, UnicodeError):
                return "invalid", calls
            calls["verifier"] += 1
            if event in ("check_failed", "test_failed", "unavailable", "timeout", "mutated"):
                return event, calls
            raise AssertionError("unlisted mock event")
        code, calls = run(b"bad", "check_failed")
        self.assertEqual((code, calls), ("invalid", {"verifier": 0, "publish": 0}))
        for event in ("check_failed", "test_failed", "unavailable", "timeout", "mutated"):
            with self.subTest(event=event):
                self.assertEqual(run(host_build("b + a"), event),
                                 (event, {"verifier": 1, "publish": 0}))

    def test_pure_parser_boundaries(self):
        base = "é".encode()
        doc = {"schema_version": 1, "fixture_id": "x", "revision": "1",
               "base_sha256": hashlib.sha256(base).hexdigest(),
               "operations": [{"path": "src/lib.rs", "start": 1, "end": 2, "replacement": "x"}]}
        with self.assertRaises(UnicodeError):
            apply_manifest(json.dumps(doc).encode(), base, "x", "1")
        result = f"EGT18_RESULT:{TOKEN}:PASS:NOT_RUN\n".encode()
        prefix = b"x" * (128 * 1024 - len(result) - 1) + b"\n"
        self.assertEqual(parse_result(prefix + result, TOKEN), ("PASS", "NOT_RUN"))
        with self.assertRaises(ValueError):
            parse_result(b"x" + prefix + result, TOKEN)

    def test_pinned_dependencies(self):
        hashes = {"manifest.py": "e36c50a100f133c4733cf4d58a3aa0f18de9634e",
                  "blackbox.py": "900b07c375ff59dfb3dcdfde287ccc79e28f6596",
                  "result.py": "b39fafbc02c6e5f8b0a7f90d3f53ea0aae1022f1",
                  "overlay.py": "68403ece53a23db111fac93ad74e6c58ff6027a8"}
        root = Path(__file__).resolve().parents[1] / "egt18"
        for name, expected in hashes.items():
            data = (root / name).read_bytes()
            blob = b"blob " + str(len(data)).encode() + b"\0" + data
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha1(blob).hexdigest(), expected)

    def test_result_rejects_duplicate_wrong_nonce_and_missing_cases(self):
        valid = f"EGT18_RESULT:{TOKEN}:PASS:PASS\n".encode()
        case = f"EGT18_CASE:{TOKEN}:case:3\n".encode()
        for data in (valid + valid + case, valid + case + case,
                     valid, valid + f"EGT18_CASE:{'b' * 32}:case:3\n".encode()):
            with self.subTest(data=data), self.assertRaises(ValueError):
                compare_output(data, TOKEN, {"case": 3})

if __name__ == "__main__":
    unittest.main()
