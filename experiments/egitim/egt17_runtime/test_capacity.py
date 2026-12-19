import math
import unittest
from capacity import estimate_seconds, validate_receipt, assess_disk, DISK_CAP, MIN_FREE, MIN_RESERVE


def receipt():
    return {"schema": 1, "profile_sha256": "a"*64, "model_sha256": "b"*64,
            "bundle_sha256": "c"*64, "eg07_parity_sha256": "d"*64,
            "load_seconds": 3.0, "reload_seconds": 4.0, "prompt_tokens": 4,
            "generated_tokens": 384, "generation_seconds": 12.0,
            "peak_cuda_bytes": 2000, "max_new_tokens": 384}


def inputs():
    return dict(download_bytes=100, download_bytes_per_second=10,
                training_updates=10, seconds_per_update=2,
                evaluation_tokens=80, generated_tokens_per_second=20,
                load_seconds=3, reload_seconds=4, overhead_seconds=9,
                safety_factor=1.5, remaining_seconds=100)


class CapacityTests(unittest.TestCase):
    def test_receipt_rate(self):
        self.assertEqual(validate_receipt(receipt())["generated_tokens_per_second"], 32)
    def test_cap_and_no_text(self):
        for name, value in (("generated_tokens", 385), ("max_new_tokens", 383),
                            ("output_text", "secret"), ("profile_sha256", "z"*64)):
            item = receipt(); item[name] = value
            with self.subTest(name=name), self.assertRaises(ValueError): validate_receipt(item)
    def test_bad_measurements(self):
        for value in (0, -1, True, float("nan"), float("inf")):
            item = receipt(); item["generation_seconds"] = value
            with self.subTest(value=value), self.assertRaises(ValueError): validate_receipt(item)
    def test_scenario_and_budget(self):
        result = estimate_seconds(**inputs())
        self.assertEqual(result["estimated_seconds"], 75)
        self.assertTrue(result["within_remaining"])
        data = inputs(); data["remaining_seconds"] = 74
        self.assertFalse(estimate_seconds(**data)["within_remaining"])
    def test_disk_projection(self):
        good=assess_disk(owned_bytes=DISK_CAP-MIN_RESERVE-1, free_bytes=MIN_FREE+1,
                         growth_bytes=1, reserve_bytes=MIN_RESERVE)
        self.assertTrue(all(good.values()))
        bad=assess_disk(owned_bytes=DISK_CAP-MIN_RESERVE, free_bytes=MIN_FREE,
                        growth_bytes=1, reserve_bytes=MIN_RESERVE)
        self.assertFalse(any(bad.values()))
        with self.assertRaises(ValueError):
            assess_disk(owned_bytes=0,free_bytes=MIN_FREE,growth_bytes=0,reserve_bytes=MIN_RESERVE-1)
        with self.assertRaises(ValueError):
            assess_disk(owned_bytes=True,free_bytes=MIN_FREE,growth_bytes=0,reserve_bytes=MIN_RESERVE)

    def test_invalid_scenarios(self):
        for name, value in (("safety_factor", 0.9), ("training_updates", True),
                            ("overhead_seconds", float("inf")), ("download_bytes", -1)):
            data = inputs(); data[name] = value
            with self.subTest(name=name), self.assertRaises(ValueError): estimate_seconds(**data)

if __name__ == "__main__": unittest.main()
