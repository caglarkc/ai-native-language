#!/usr/bin/env python3
"""Pre-use local artifact and rights check; this does not grant publication rights."""
import hashlib,json,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]
policy=json.loads((root/'docs/contracts/data-policy.json').read_text())
manifest=json.loads((root/'docs/evidence/F01-T02/dependencies.json').read_text())
selection=json.loads((root/'docs/evidence/F01-T02/classpath.json').read_text())['selected']
records={x['id']:x for x in manifest['entries']}; seen=set(); classes=set()
for coordinate in selection:
    entry=records[coordinate]; group,artifact,_=coordinate.split(':')
    assert (group,artifact) not in seen;seen.add((group,artifact))
    assert entry['permissions']['evaluate']['status']=='allowed' and entry['same_revision_license_url_and_sha256']['sha256']
    name,expected=next(iter(entry['artifact_file_sha256'].items()));path=root/'.agent-local/f01-t02/m2'/name
    assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
    with zipfile.ZipFile(path) as jar:
        for item in jar.namelist():
            if item.endswith('.class') and not item.startswith('META-INF/') and item!='module-info.class':
                assert item not in classes, f'duplicate class {item}'
                classes.add(item)
jdk=next(x for x in policy['selected_external_artifacts'] if x['id']=='temurin-21.0.13+9')
assert jdk['permissions']['evaluate']['status']=='allowed'
assert hashlib.sha256((root/'.agent-local/f01-t02/jdk.tar.gz').read_bytes()).hexdigest()==next(iter(jdk['artifact_file_sha256'].values()))
print(f'PASS: pinned JDK and {len(selection)} selected JARs match local hashes, rights fields and no duplicate classes; not a complete dependency graph.')
