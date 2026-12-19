"""Run one fixed-fixture trial using reviewed, locally prepared trusted assets."""
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import tempfile

from overlay import build_overlay
from blackbox import make_overlay, compare_output, parse_check
from disk_budget import reserve, START_FREE, OWNED
from runner import run_trusted

KERNEL_SHA = '9704c5270982d8e4fabf85a9aa3a0457c130c582be47ec1b8396e784486a779a'
PUBLIC_FIXTURE_SHA = '664ea0bec2539b989621b03f1d4de90080764458376093ef690c3b5157fc6796'
PUBLIC_ORACLE_SHA = 'b859260ea28b4692dd5ccac75fe0561f63f8a9a73cd915b6594758946b4af180'


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run_trial(raw, assets, launcher, trusted_base_sha, trusted_launcher_sha,
              fixture, revision, base, oracle, trusted_fixture_sha, trusted_oracle_sha):
    # This prototype includes the oracle in the guest and is public-smoke only.
    if (fixture, revision, trusted_fixture_sha, trusted_oracle_sha) != (
            'addition-v1', '1', PUBLIC_FIXTURE_SHA, PUBLIC_ORACLE_SHA):
        raise ValueError('public synthetic fixture only')
    if hashlib.sha256(base).hexdigest() != trusted_fixture_sha or hashlib.sha256(oracle).hexdigest() != trusted_oracle_sha:
        raise ValueError('untrusted fixture or oracle')
    nonce = secrets.token_hex(16)
    overlay = build_overlay(raw, nonce, fixture, revision, base, oracle)  # Reject before any process starts.
    assets = Path(assets).resolve(strict=True)
    if assets not in OWNED or Path(launcher).resolve(strict=True).parent != assets:
        raise ValueError('assets must be in an owned directory')
    kernel, base = assets / 'Image', assets / 'base.gz'
    if any(path.is_symlink() for path in (kernel, base, Path(launcher))):
        raise ValueError('symlink asset')
    if base.stat().st_size > 1024 ** 3 or digest(base) != trusted_base_sha:
        raise ValueError('untrusted base')
    if digest(kernel) != KERNEL_SHA or digest(launcher) != trusted_launcher_sha:
        raise ValueError('untrusted launcher or kernel')
    reserve(base.stat().st_size + len(overlay), START_FREE)
    name = None
    try:
        with tempfile.NamedTemporaryFile(prefix='trial-', suffix='.gz', dir=assets, delete=False) as output:
            name = output.name
            with base.open('rb') as source:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            output.write(overlay)
        stat = os.statvfs(assets)
        if stat.f_bavail * stat.f_frsize < 6442450944:
            raise ValueError('insufficient free space before boot')
        return run_trusted(Path(launcher).resolve(strict=True), kernel, name, nonce)
    finally:
        if name:
            Path(name).unlink(missing_ok=True)


def run_blackbox(raw, assets, launcher, trusted_base_sha, trusted_launcher_sha,
                 fixture, revision, base, trusted_fixture_sha, mode, inputs=(), expected=None,
                 driver=None, trusted_driver_sha=None):
    if hashlib.sha256(base).hexdigest() != trusted_fixture_sha:
        raise ValueError('untrusted fixture')
    if mode == 'check' and (inputs or expected is not None):
        raise ValueError('check contains final data')
    if mode == 'final':
        if not isinstance(expected, dict) or set(expected) != {row[0] for row in inputs}:
            raise ValueError('expected IDs')
        if any(type(v) is not int or not 0 <= v <= 4294967295 for v in expected.values()):
            raise ValueError('expected values')
    nonce = secrets.token_hex(16)
    overlay = make_overlay(raw, nonce, fixture, revision, base, mode, inputs, driver, trusted_driver_sha)
    assets = Path(assets).resolve(strict=True)
    if assets not in OWNED or Path(launcher).resolve(strict=True).parent != assets:
        raise ValueError('assets must be in an owned directory')
    kernel, image = assets / 'Image', assets / 'base.gz'
    if any(path.is_symlink() for path in (kernel, image, Path(launcher))):
        raise ValueError('symlink asset')
    if image.stat().st_size > 1024 ** 3 or digest(image) != trusted_base_sha:
        raise ValueError('untrusted base')
    if digest(kernel) != KERNEL_SHA or digest(launcher) != trusted_launcher_sha:
        raise ValueError('untrusted launcher or kernel')
    reserve(image.stat().st_size + len(overlay), START_FREE)
    name = None
    try:
        with tempfile.NamedTemporaryFile(prefix='trial-', suffix='.gz', dir=assets, delete=False) as output:
            name = output.name
            with image.open('rb') as source:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            output.write(overlay)
        stat = os.statvfs(assets)
        if stat.f_bavail * stat.f_frsize < 6442450944:
            raise ValueError('insufficient free space before boot')
        parser = (lambda data, token: compare_output(data, token, expected)) if mode == 'final' else parse_check
        return run_trusted(Path(launcher).resolve(strict=True), kernel, name, nonce, parser=parser)
    finally:
        if name:
            Path(name).unlink(missing_ok=True)
