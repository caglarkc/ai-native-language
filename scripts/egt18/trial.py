"""Run one fixed-fixture trial using reviewed, locally prepared trusted assets."""
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import tempfile

from overlay import build_overlay
from runner import run_trusted

KERNEL_SHA = '9704c5270982d8e4fabf85a9aa3a0457c130c582be47ec1b8396e784486a779a'


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run_trial(raw, assets, launcher, trusted_base_sha, trusted_launcher_sha,
              fixture, revision, base, oracle, trusted_fixture_sha, trusted_oracle_sha):
    if hashlib.sha256(base).hexdigest() != trusted_fixture_sha or hashlib.sha256(oracle).hexdigest() != trusted_oracle_sha:
        raise ValueError('untrusted fixture or oracle')
    nonce = secrets.token_hex(16)
    overlay = build_overlay(raw, nonce, fixture, revision, base, oracle)  # Reject before any process starts.
    assets = Path(assets).resolve(strict=True)
    kernel, base = assets / 'Image', assets / 'base.gz'
    if base.stat().st_size > 1024 ** 3 or digest(base) != trusted_base_sha:
        raise ValueError('untrusted base')
    if digest(kernel) != KERNEL_SHA or digest(launcher) != trusted_launcher_sha:
        raise ValueError('untrusted launcher or kernel')
    stat = os.statvfs(assets)
    if stat.f_bavail * stat.f_frsize < 6442450944:
        raise ValueError('insufficient free space')
    name = None
    try:
        with tempfile.NamedTemporaryFile(prefix='trial-', suffix='.gz', dir=assets, delete=False) as output:
            name = output.name
            with base.open('rb') as source:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            output.write(overlay)
        return run_trusted(Path(launcher).resolve(strict=True), kernel, name, nonce)
    finally:
        if name:
            Path(name).unlink(missing_ok=True)
