#!/usr/bin/env python3
"""Fetch fixed Rust source blobs as data only and compare syntax text on an ephemeral runner."""
import concurrent.futures, hashlib, json, os, pathlib, subprocess, tempfile, time, urllib.error, urllib.request
SHA = 'c09d69fa8ef5a1470c4bba70b1f875733113d014'
API = 'https://api.github.com/repos/rust-lang/rust/git/trees/'
def get(url, auth=False):
    headers = {'User-Agent': 'prust-dn01', 'Accept': 'application/vnd.github+json'}
    if auth: headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=45) as r: return r.read()
        except (OSError, urllib.error.HTTPError):
            if attempt == 3: raise
            time.sleep(2 ** attempt)
def tree(sha):
    result = json.loads(get(API + sha + '?recursive=1', True))
    if result['truncated']: raise RuntimeError('truncated tree ' + sha)
    return result['tree']
def child(sha, name):
    data = json.loads(get(API + sha, True))
    return next(x['sha'] for x in data['tree'] if x['path'] == name and x['type'] == 'tree')
root = json.loads(get(API + SHA, True))
roots = {x['path']:x['sha'] for x in root['tree'] if x['type'] == 'tree'}
ui = child(roots['tests'], 'ui')
paths = []
for prefix, sha in [('tests/ui/', ui), ('compiler/', roots['compiler'])]:
    items = [prefix+x['path'] for x in tree(sha) if x['type'] == 'blob' and x['path'].endswith('.rs')]
    items.sort(key=lambda p: hashlib.sha256(p.encode()).digest())
    if len(items) < 500: raise RuntimeError('insufficient ' + prefix)
    paths.extend(items[:500])
start = time.monotonic()
with tempfile.TemporaryDirectory() as tmp:
    def fetch(pair):
        i, path = pair
        try:
            data = get('https://raw.githubusercontent.com/rust-lang/rust/' + SHA + '/' + urllib.request.quote(path))
            dest = pathlib.Path(tmp) / str(i); dest.write_bytes(data)
            return str(dest), hashlib.sha256(data).hexdigest(), None
        except Exception as e: return None, None, repr(e)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool: fetched = list(pool.map(fetch, enumerate(paths)))
    proc = subprocess.run(['target/debug/examples/feasibility'], input=''.join(f'{p}\n' for p,_,_ in fetched if p), text=True, capture_output=True)
    outcomes = iter(proc.stdout.splitlines())
    rows=[]
    for path, (local, digest, error) in zip(paths,fetched):
        rows.append({'path':path,'sha256':digest,'result':next(outcomes,'unprocessed') if local else 'download_error','error':error})
    probes = {'bom': b'\xef\xbb\xbffn main() {}\n', 'shebang': b'#!/usr/bin/env rustx\nfn main() {}\n', 'standalone_cr': b'fn main() {}\r', 'crlf': b'fn main() {}\r\n'}
    probe_paths = []
    for name, content in probes.items():
        target = pathlib.Path(tmp) / ('probe-' + name); target.write_bytes(content); probe_paths.append(str(target))
    probe_run = subprocess.run(['target/debug/examples/feasibility'], input=''.join(p+'\n' for p in probe_paths), text=True, capture_output=True)
    probe_results = dict(zip(probes, probe_run.stdout.splitlines()))
    report={'probes':probe_results, 'probe_exit':probe_run.returncode, 'source_sha':SHA,'selection':'500 each tests/ui and compiler; ascending SHA-256 of UTF-8 path', 'edition':'2024', 'duration_seconds':round(time.monotonic()-start,2), 'process_exit':proc.returncode,'stderr':proc.stderr[-10000:], 'rows':rows}
    pathlib.Path('dn01-results.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:sum(x['result']==k for x in rows) for k in sorted({x['result'] for x in rows})}))
    if proc.returncode: raise SystemExit(proc.returncode)
