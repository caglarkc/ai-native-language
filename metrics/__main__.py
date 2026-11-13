"""Run a single CPU attempt from a JSON request; stdout/stderr are not retained."""
import argparse
import json
from .harness import Ledger, initialize_authority, summarize

p = argparse.ArgumentParser()
p.add_argument('request', help='JSON request containing manifest, ledger, command and optional attempt settings')
a = p.parse_args()
with open(a.request, encoding='utf-8') as f:
    req = json.load(f)
if req.get('action') == 'initialize_authority':
    print(json.dumps({'authority_root': str(initialize_authority(req.get('authority_root')))}))
elif req.get('action') == 'summarize':
    print(json.dumps(summarize(req['tasks']), sort_keys=True))
else:
    ledger = Ledger(req['ledger'], req['manifest'], req.get('limits'), authority_root=req.get('authority_root'))
    try:
        if req.get('action') == 'finalize':
            print(json.dumps({'wall_seconds': ledger.finalize(), 'totals': ledger.totals()}, sort_keys=True))
        else:
            print(json.dumps(ledger.run(req['command'], **req.get('attempt', {})), sort_keys=True))
    finally:
        ledger.close()
