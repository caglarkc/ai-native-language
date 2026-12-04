"""AMD64 SysV multi-entry output through the C project lowering."""
from .emit_c_project_v02 import emit_c_project
from .emit_amd64_v02 import compile_amd64

def emit_amd64_project(collection,*,compiler=None):
    result=emit_c_project(collection)
    output={'source':compile_amd64(result['source'],compiler=compiler),'public':result['public'],'status':'unverified'}
    if 'effectManifest' in result: output['effectManifest']=result['effectManifest']
    return output
