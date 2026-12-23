"""Fixed test-only worker wrapper; synthetic generator, no live admission."""
import contextlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import file_handoff as fh
import offline_handoff
import paired
import owned_worker

class Generator:
    def generate(self,prompt,**kwargs):
        task=json.loads(prompt.removesuffix('\ncargo check failed'))['task']
        return paired.canonical({'schema_version':1,'fixture_id':task['id'],'revision':task['revision'],
            'base_sha256':task['base_sha256'],'operations':[{'kind':task['kind'],'path':task['path'],
            'start':task['start'],'end':task['end'],'replacement':'1 + 1'}]})
@contextlib.contextmanager
def opened(request,**args):
    if request['active']['run_id']!='run' or args['trusted_scope_sha']!='a'*64: raise ValueError('synthetic scope')
    yield offline_handoff.ModelEnd(Generator(),expected_run='run')
class Loader:
    def exec_module(self,module): module._open_owned_projection_callback=opened
class Spec:
    loader=Loader()
original=owned_worker.importlib.util.spec_from_file_location
original_module=owned_worker.importlib.util.module_from_spec
def spec(name,path):
    if name=='egt09_worker_entry':return Spec()
    return original(name,path)
def module_from_spec(item):
    if isinstance(item,Spec):
        import types
        return types.ModuleType('synthetic_entry')
    return original_module(item)
owned_worker.importlib.util.spec_from_file_location=spec
owned_worker.importlib.util.module_from_spec=module_from_spec
try:owned_worker.main()
except BaseException:sys.exit(1)
