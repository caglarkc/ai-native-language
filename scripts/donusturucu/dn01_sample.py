#!/usr/bin/env python3
"""Compare fixed Rust source blobs as data on an ephemeral runner."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SHA = 'c09d69fa8ef5a1470c4bba70b1f875733113d014'
API = 'https://api.github.com/repos/rust-lang/rust/git/trees/'


def get(url, auth=False):
    headers = {'User-Agent': 'prust-dn01', 'Accept': 'application/vnd.github+json'}
    if auth:
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read()
        except (OSError, urllib.error.HTTPError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def tree(sha):
    result = json.loads(get(API + sha + '?recursive=1', True))
    if result['truncated']:
        raise RuntimeError('truncated tree ' + sha)
    return result['tree']


def child(sha, name):
    data = json.loads(get(API + sha, True))
    return next(x['sha'] for x in data['tree'] if x['path'] == name and x['type'] == 'tree')


root = json.loads(get(API + SHA, True))
roots = {x['path']: x['sha'] for x in root['tree'] if x['type'] == 'tree'}
paths = []
for prefix, sha in [('tests/ui/', child(roots['tests'], 'ui')), ('compiler/', roots['compiler'])]:
    items = [prefix + x['path'] for x in tree(sha)
             if x['type'] == 'blob' and x['path'].endswith('.rs')]
    items.sort(key=lambda path: hashlib.sha256(path.encode()).digest())
    if len(items) < 500:
        raise RuntimeError('insufficient ' + prefix)
    paths.extend(items[:500])

start = time.monotonic()
with tempfile.TemporaryDirectory() as tmp:
    def fetch(pair):
        index, path = pair
        try:
            url = 'https://raw.githubusercontent.com/rust-lang/rust/' + SHA + '/' + urllib.parse.quote(path)
            data = get(url)
            dest = Path(tmp) / str(index)
            dest.write_bytes(data)
            return str(dest), hashlib.sha256(data).hexdigest(), None
        except Exception as error:
            return None, None, repr(error)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        fetched = list(pool.map(fetch, enumerate(paths)))
    available = [path for path, _, _ in fetched if path]
    child_env = {key: value for key, value in os.environ.items() if key != 'GH_TOKEN'}
    process = subprocess.run(
        ['target/debug/examples/feasibility'], input=''.join(p + '\n' for p in available),
        text=True, capture_output=True, check=False, env=child_env,
    )
    output_lines = process.stdout.splitlines()
    outcomes = iter(output_lines)
    rows = []
    for path, (local, digest, error) in zip(paths, fetched):
        result = next(outcomes, 'unprocessed') if local else 'download_error'
        rows.append({'path': path, 'sha256': digest, 'result': result, 'error': error})

    probes = {'bom': b'\xef\xbb\xbffn main() {}\n',
              'shebang': b'#!/usr/bin/env rustx\nfn main() {}\n',
              'standalone_cr': b'fn main() {}\r', 'crlf': b'fn main() {}\r\n'}
    probe_paths = []
    for name, content in probes.items():
        target = Path(tmp) / ('probe-' + name)
        target.write_bytes(content)
        probe_paths.append(str(target))
    probe_run = subprocess.run(
        ['target/debug/examples/feasibility'], input=''.join(p + '\n' for p in probe_paths),
        text=True, capture_output=True, check=False, env=child_env,
    )
    probe_lines = probe_run.stdout.splitlines()
    probe_results = dict(zip(probes, probe_lines))
    kinds = sorted({row['result'] for row in rows})
    counts = {
        group: {kind: sum(row['result'] == kind and
                          (group == 'all' or row['path'].startswith(group)) for row in rows)
                for kind in kinds}
        for group in ['all', 'tests/ui/', 'compiler/']
    }
    genuine_results = {'equal', 'different', 'invalid_utf8', 'panic'}
    genuine_probes = {'equal', 'different', 'panic'}
    incomplete = [row for row in rows if row['result'] not in genuine_results]
    probe_broken = (len(probe_lines) != len(probes) or
                    any(result not in genuine_probes for result in probe_lines))
    equal_count = counts['all'].get('equal', 0)
    ratio = equal_count / len(paths)
    fallback_required = equal_count * 100 < 99 * len(paths)
    complete = (not process.returncode and not probe_run.returncode and not incomplete
                and not probe_broken and len(output_lines) == len(available))
    report = {
        'source_sha': SHA, 'selection': '500 each tests/ui and compiler; ascending SHA-256 of UTF-8 path',
        'edition': '2024', 'duration_seconds': round(time.monotonic() - start, 2),
        'process_exit': process.returncode, 'stderr_sha256': hashlib.sha256(process.stderr.encode()).hexdigest(),
        'expected_output_lines': len(available), 'actual_output_lines': len(output_lines),
        'probes': probe_results, 'probe_exit': probe_run.returncode,
        'expected_probe_lines': len(probes), 'actual_probe_lines': len(probe_lines),
        'complete': complete, 'equal_ratio': ratio, 'tree_sitter_comparison_required': fallback_required,
        'counts': counts, 'rows': rows,
    }
    Path('dn01-results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'counts': counts, 'complete': complete, 'equal_ratio': ratio,
                      'tree_sitter_comparison_required': fallback_required}))
    if not complete:
        raise SystemExit(1)
