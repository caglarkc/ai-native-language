"""Owned arithmetic fixture for subprocess tests only; no model or checker."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import file_handoff as fh
import offline_handoff as handoff
import paired

class FixtureGenerator:
    def generate(self, prompt, **kwargs):
        task=json.loads(prompt.removesuffix('\ncargo check failed'))['task']
        return paired.canonical({'schema_version':1,'fixture_id':task['id'],'revision':task['revision'],
            'base_sha256':task['base_sha256'],'operations':[{'kind':task['kind'],'path':task['path'],
            'start':task['start'],'end':task['end'],'replacement':'1 + 1'}]})

endpoint=handoff.ModelEnd(FixtureGenerator(),expected_run='run')
for line in sys.stdin:
    item=json.loads(line)
    result=endpoint.generate(item['projection'],trusted_projection_sha256=item['projection_sha256'],
        permit=item.get('permit'),trusted_permit_sha256=item.get('permit_sha256'))
    print(paired.canonical({'result':result,'result_sha256':fh.digest(result)}),flush=True)
