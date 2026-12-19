#!/usr/bin/env python3
"""Reproduce two owned data-only metadata observations; never builds fixture code."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

REPO = Path(__file__).resolve().parents[2]
PIN = '8318f3ebb256178e7b7efc6d2d3209683871fa81'
FIXTURES = 'tests/prust-fixtures/project/'
CASES = [('roundtrip-package-assertion', 'small'), ('roundtrip-workspace-path-dependency', 'workspace')]
OUT = REPO / 'prust/target/debug/build'

def require(condition, message):
    if not condition:
        raise ValueError(message)

def git_json(path):
    return json.loads(subprocess.check_output(['git', 'show', f'{PIN}:{path}'], cwd=REPO))

def u(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)

def proof(entries):
    preimage = b'PRUST-TREE-02\0' + u(len(entries))
    for e in entries:
        path = bytes.fromhex(e['path_hex'])
        kind = {'file': 0, 'directory': 1}[e['kind']]
        preimage += u(len(path)) + path + u(kind) + u(int(e['mode'], 8) & 0o111)
        if kind == 0:
            preimage += hashlib.sha256(bytes.fromhex(e['content_hex'])).digest()
    return preimage, hashlib.sha256(preimage).hexdigest()

def inspect(root):
    entries = []
    for path in sorted(root.rglob('*'), key=lambda p: os.fsencode(p.relative_to(root).as_posix())):
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            kind = 'directory'
        elif stat.S_ISREG(info.st_mode):
            kind = 'file'
        else:
            raise ValueError('unexpected entry kind')
        item = {'path_hex': os.fsencode(path.relative_to(root).as_posix()).hex(), 'kind': kind, 'mode': f'{stat.S_IMODE(info.st_mode):04o}'}
        if kind == 'file':
            item['content_hex'] = path.read_bytes().hex()
        entries.append(item)
    return entries

def compile_verifier(temp, rustc):
    deps = [str(p) for p in OUT.glob('*/**/out') if p.is_dir()]
    flags = [arg for p in deps for arg in ('-L', f'dependency={p}')]
    cargo = OUT / 'cargo_metadata/62d3dbc345228f1a/out/libcargo_metadata-62d3dbc345228f1a.rlib'
    toml = OUT / 'toml_edit/a5efddf2665ce3c7/out/libtoml_edit-a5efddf2665ce3c7.rlib'
    library = temp / 'libprust_project.rlib'
    subprocess.run([str(rustc), '--edition=2024', '--crate-name', 'prust_project', '--crate-type', 'lib', str(REPO / 'prust/prust-project/src/lib.rs'), '--extern', f'cargo_metadata={cargo}', '--extern', f'toml_edit={toml}', *flags, '-o', str(library)], check=True, capture_output=True)
    exe = temp / 'verify_metadata'
    subprocess.run([str(rustc), '--edition=2024', str(REPO / 'scripts/donusturucu/verify_metadata_capture.rs'), '--extern', f'cargo_metadata={cargo}', '--extern', f'prust_project={library}', *flags, '-o', str(exe)], check=True, capture_output=True)
    return exe

def main():
    cargo = Path(subprocess.check_output(['rustup', 'which', '--toolchain', '1.100.1', 'cargo'], text=True, stderr=subprocess.PIPE).strip())
    rustc = Path(subprocess.check_output(['rustup', 'which', '--toolchain', '1.100.1', 'rustc'], text=True, stderr=subprocess.PIPE).strip())
    require(subprocess.check_output([str(cargo), '--version'], text=True, stderr=subprocess.PIPE).startswith('cargo 1.100.1 '), 'unexpected Cargo version')
    local = REPO / '.agent-local'
    require(not local.is_symlink(), 'staging directory must not be a symlink')
    local.mkdir(exist_ok=True)
    require(local.is_dir() and not local.is_symlink(), 'invalid staging directory')
    with tempfile.TemporaryDirectory(prefix='dn31-metadata-', dir=local) as temporary:
        temp = Path(temporary)
        verifier = compile_verifier(temp, rustc)
        for case, label in CASES:
            recipe = git_json(f'{FIXTURES}{case}/input/recipe.json')
            expect = git_json(f'{FIXTURES}{case}/expect.json')
            entries = recipe['entries']
            require(entries == expect['entries'], f'{label}: recipe/expect mismatch')
            preimage, digest = proof(entries)
            require(preimage.hex() == expect['tree_digest_preimage_hex'] and digest == expect['tree_digest_hex'], f'{label}: tree proof mismatch')
            root = temp / label
            root.mkdir()
            for entry in entries:
                raw = bytes.fromhex(entry['path_hex'])
                require(bool(raw) and all(part not in (b'', b'.', b'..') for part in raw.split(b'/')), f'{label}: invalid recipe path')
                path = root / os.fsdecode(raw)
                require(path.parent.is_dir() and not path.parent.is_symlink(), f'{label}: invalid recipe parent')
                if entry['kind'] == 'directory':
                    path.mkdir()
                elif entry['kind'] == 'file':
                    path.write_bytes(bytes.fromhex(entry['content_hex']))
                else:
                    raise ValueError('unexpected entry')
                path.chmod(int(entry['mode'], 8))
            require(inspect(root) == entries, f'{label}: materialization mismatch')
            cmd = [str(cargo), 'metadata', '--offline', '--locked', '--no-deps', '--format-version', '1', '--manifest-path', str(root / 'Cargo.toml')]
            proc = subprocess.run(cmd, cwd=root, capture_output=True)
            require(proc.returncode == 0, f'{label}: metadata exit {proc.returncode}')
            metadata = json.loads(proc.stdout)
            require(metadata.get('version') == 1 and type(metadata.get('version')) is int, f'{label}: metadata version mismatch')
            require(inspect(root) == entries and proof(inspect(root)) == (preimage, digest), f'{label}: post-metadata tree mismatch')
            stdout = temp / f'{label}.json'
            stdout.write_bytes(proc.stdout)
            verification = subprocess.run([str(verifier), str(root), str(stdout), label], capture_output=True, text=True)
            require(verification.returncode == 0, f'{label}: Rust verifier exit {verification.returncode}')
            print(f'{label}: metadata exit=0 version=1 tree={digest} pre/post=equal {verification.stdout.strip()}')
            if label == 'workspace':
                absent = root / 'missing/Cargo.toml'
                require(not absent.exists() and not absent.is_symlink(), 'workspace: missing manifest must be absent')
                failure_cmd = [str(cargo), 'metadata', '--offline', '--locked', '--no-deps', '--format-version', '1', '--manifest-path', str(absent)]
                failure = subprocess.run(failure_cmd, cwd=root, capture_output=True)
                require(failure.returncode != 0, 'workspace: missing manifest unexpectedly succeeded')
                require(inspect(root) == entries, 'workspace: failure changed tree')
                fallback = subprocess.run([str(verifier), str(root), str(stdout), label, 'fallback'], capture_output=True, text=True)
                require(fallback.returncode == 0, 'workspace: fallback verifier failed')
                print(f'workspace missing manifest: metadata exit={failure.returncode} {fallback.stdout.strip()}')

if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, KeyError) as error:
        print(f'evidence failed: {type(error).__name__}')
        raise SystemExit(1) from None
