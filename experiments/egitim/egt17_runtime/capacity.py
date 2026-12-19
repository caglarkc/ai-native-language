"""Pure public synthetic measurement arithmetic; never authorizes or runs a model."""
import math
import re

_SHA = re.compile(r"^[0-9a-f]{64}$")
_KEYS = {"schema", "profile_sha256", "model_sha256", "bundle_sha256",
         "eg07_parity_sha256", "load_seconds", "reload_seconds",
         "prompt_tokens", "generated_tokens", "generation_seconds",
         "peak_cuda_bytes", "max_new_tokens"}


def _number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("invalid " + name)
    return value


def _count(value, name, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError("invalid " + name)
    return value


def validate_receipt(receipt):
    """Check only format and arithmetic; hashes are not proof of EGT-07 acceptance."""
    if not isinstance(receipt, dict) or set(receipt) != _KEYS or type(receipt["schema"]) is not int or receipt["schema"] != 1:
        raise ValueError("receipt schema")
    for name in ("profile_sha256", "model_sha256", "bundle_sha256", "eg07_parity_sha256"):
        if not isinstance(receipt[name], str) or not _SHA.fullmatch(receipt[name]):
            raise ValueError("invalid " + name)
    for name in ("load_seconds", "reload_seconds", "generation_seconds"):
        _number(receipt[name], name)
    for name in ("prompt_tokens", "generated_tokens", "peak_cuda_bytes"):
        _count(receipt[name], name)
    if type(receipt["max_new_tokens"]) is not int or receipt["max_new_tokens"] != 384:
        raise ValueError("generation cap must be 384")
    if receipt["generated_tokens"] > receipt["max_new_tokens"]:
        raise ValueError("generation exceeds cap")
    return {"generated_tokens_per_second": receipt["generated_tokens"] / receipt["generation_seconds"],
            "peak_cuda_bytes": receipt["peak_cuda_bytes"]}


def estimate_seconds(*, download_bytes, download_bytes_per_second,
                     training_updates, seconds_per_update,
                     evaluation_tokens, generated_tokens_per_second,
                     load_seconds, reload_seconds, overhead_seconds,
                     safety_factor, remaining_seconds):
    """Calculate a scenario only; counts/rates must have independent provenance."""
    _count(download_bytes, "download_bytes", 0)
    _count(training_updates, "training_updates", 0)
    _count(evaluation_tokens, "evaluation_tokens", 0)
    for value, name in ((download_bytes_per_second, "download rate"),
                        (seconds_per_update, "update time"),
                        (generated_tokens_per_second, "generation rate"),
                        (load_seconds, "load time"), (reload_seconds, "reload time"),
                        (overhead_seconds, "overhead"), (safety_factor, "safety factor"),
                        (remaining_seconds, "remaining time")):
        _number(value, name)
    if safety_factor < 1:
        raise ValueError("safety factor below one")
    seconds = safety_factor * (download_bytes / download_bytes_per_second
              + training_updates * seconds_per_update
              + evaluation_tokens / generated_tokens_per_second
              + load_seconds + reload_seconds + overhead_seconds)
    if not math.isfinite(seconds):
        raise ValueError("nonfinite estimate")
    return {"estimated_seconds": seconds, "remaining_seconds": remaining_seconds,
            "within_remaining": seconds <= remaining_seconds}
