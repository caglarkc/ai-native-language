#!/usr/bin/env python3
"""Compare DN-30 capture with pinned hand expectations; no fixture code is executed."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types

FIXTURES = '296636e47c6a557f1afaf2a926b5db9ceae46f6b'
DECODER = 'ced40939579f083a1f7def92be8b0460f87ab47f'

def git(path, rev=FIXTURES):
    return subprocess.check_output(['git', 'show', f'{rev}:{path}'])

def module(name, source):
    result = types.ModuleType(name)
    exec(compile(source, name, 'exec'), result.__dict__)
    return result

materializer = module('materialize', git('tests/prust-fixtures/materialize.py'))
decoder = module('decoder', git('reference/py-decoder/prust_decoder.py', DECODER))
paths = subprocess.check_output(['git', 'ls-tree', '-r', '--name-only', FIXTURES,
                                 'tests/prust-fixtures/project'], text=True).splitlines()
recipes = sorted(p for p in paths if p.endswith('/input/recipe.json'))
if len(recipes) != 58:
    raise SystemExit(f'expected 58 fixtures, found {len(recipes)}')
results = {'pass': 0, 'unsupported': 0, 'fail': 0}
for path in recipes:
    name = path.split('/')[-3]
    recipe = json.loads(git(path))
    expected = json.loads(git(path.replace('/input/recipe.json', '/expect.json')))
    try:
        with tempfile.TemporaryDirectory(prefix='dn30-evidence-') as tmp:
            class ExistingRoot:
                def __init__(self, **kwargs): pass
                def __enter__(self): return tmp
                def __exit__(self, *args): return False
            original = materializer.tempfile.TemporaryDirectory
            materializer.tempfile.TemporaryDirectory = ExistingRoot
            try:
                materializer.run(recipe)
            finally:
                materializer.tempfile.TemporaryDirectory = original
            excluded = expected.get('excluded_paths_hex', [])
            extra = [x for x in excluded if x not in ('2e676974', '746172676574')]
            p = subprocess.run(['prust/target/debug/examples/capture_evidence', tmp, *extra],
                               capture_output=True, text=True, timeout=60)
            if p.returncode:
                raise RuntimeError('capture: ' + p.stderr[:1000])
            rows, collisions, special, digest = [], [], [], None
            for line in p.stdout.splitlines():
                fields = line.split('\t')
                if fields[0] == 'digest': digest = bytes.fromhex(fields[1])
                elif fields[0] == 'entry': rows.append((bytes.fromhex(fields[1]), fields[2], int(fields[3]), bytes.fromhex(fields[4])))
                elif fields[0] == 'collision': collisions.append((bytes.fromhex(fields[1]), bytes.fromhex(fields[2])))
                elif fields[0] == 'special': special.append(fields[1])
                else: raise ValueError('unknown output row')
            want = []
            for e in expected['entries']:
                kind = e['kind']
                mode = int(e.get('mode', {'file':'0600', 'directory':'0700', 'symlink':'0777'}[kind]), 8)
                value = materializer.content(e) if kind == 'file' else bytes.fromhex(e['target_hex']) if kind == 'symlink' else b''
                want.append((bytes.fromhex(e['path_hex']), kind, mode, value))
            want.sort()
            if rows != want: raise AssertionError(f'tree mismatch: got {rows!r}; expected {want!r}')
            ref = [(p, {'file':0,'directory':1,'symlink':2}[k], m,
                    hashlib.sha256(v).digest() if k == 'file' else v) for p,k,m,v in want]
            if decoder.tree_digest(ref) != digest: raise AssertionError('independent tree digest mismatch')
            case_pairs = [(a[0], b[0]) for i,a in enumerate(want) for b in want[i+1:]
                          if a[0].lower() == b[0].lower()]
            if collisions != case_pairs or special: raise AssertionError('collision or special output mismatch')
        status = 'pass'
    except materializer.Unsupported as error:
        status = 'unsupported'; print(f'UNSUPPORTED {name}: {error}')
    except Exception as error:
        status = 'fail'; print(f'FAIL {name}: {type(error).__name__}: {error}')
    results[status] += 1
    if status == 'pass': print(f'PASS {name}')
print(json.dumps({'fixtures_sha':FIXTURES, 'decoder_sha':DECODER, 'results':results}, sort_keys=True))
if results['fail'] or results['unsupported']: sys.exit(1)
