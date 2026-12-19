"""Read-only Colab target and installed package checks. Does not install packages."""
import hashlib
import importlib.metadata
import platform
import re
import sys
from pathlib import Path

LOCK_SHA256 = "3eabbf6ad3f76c1c3073244cef56bc949c8f4d8a16177059a7422a70b1fe0f18"
LINE = re.compile(r"^([A-Za-z0-9_.-]+)==([^ ;\\]+)")
TORCH = "torch @ https://download-r2.pytorch.org/whl/cu128/torch-2.8.0%2Bcu128-cp312-cp312-manylinux_2_28_x86_64.whl#sha256=4354fc05bb79b208d6995a04ca1ceef6a9547b1c4334435574353d381c55087c"

def target():
    if sys.implementation.name != "cpython" or tuple(sys.version_info[:3]) != (3, 12, 16):
        raise ValueError("requires CPython 3.12.16")
    if sys.platform != "linux" or platform.machine() != "x86_64":
        raise ValueError("requires Linux x86_64")
    family, version = platform.libc_ver()
    try:
        supported = family == "glibc" and tuple(int(i) for i in version.split(".")[:2]) >= (2, 28)
    except ValueError:
        supported = False
    if not supported:
        raise ValueError("requires glibc >= 2.28")

def pinned_versions(lock_path):
    raw = Path(lock_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != LOCK_SHA256:
        raise ValueError("lock hash mismatch")
    result = {}
    for line in raw.decode("utf-8").splitlines():
        if line.startswith("torch @ "):
            if not line.startswith(TORCH):
                raise ValueError("torch URL mismatch")
            result["torch"] = "2.8.0+cu128"
        else:
            match = LINE.match(line)
            if match:
                result[match.group(1)] = match.group(2)
    if len(result) != 64 or "torch" not in result:
        raise ValueError("incomplete lock")
    return result

def installed(lock_path):
    target()
    for name, wanted in pinned_versions(lock_path).items():
        try:
            found = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError as exc:
            raise ValueError("missing package: " + name) from exc
        if found != wanted:
            raise ValueError("wrong package version: " + name)

if __name__ == "__main__":
    installed(Path(__file__).with_name("requirements.lock"))
    print("Target and installed distribution versions match. GPU ABI and wheel provenance require separate checks.")
