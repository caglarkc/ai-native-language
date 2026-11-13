"""Strict API 0.1 request preflight, without a transport or operation dispatcher."""
import re
import time
from .codec import MAX_PACKAGE, MAX_DEPTH, canonical, fail, parse

ID=re.compile(r'(?!0{32}$)[0-9a-f]{32}\Z')
OPS={
 'importProject':('files','build','profile','core'),
 'validateProgram':('program','core'),
 'encode':('program','codec','core','includeR','includeTrace'),
 'decode':('artifact','acceptedCodec','core'),
 'buildContext':('program','scope','core','model'),
 'proposeEdit':('program','request','contextHash','core','model'),
 'applyTransaction':('program','transactionId','action'),
 'emitProject':('program','targetProfile','core'),
 'runChecks':('artifacts','checks'),
 'mapDiagnostics':('trace','diagnostics'),
 'rollback':('program','targetRevision','transactionId'),
 'migrate':('program','source','target'),
}
CAPS={'inputBytes':MAX_PACKAGE,'outputBytes':MAX_PACKAGE,'nodes':1000000,'depth':MAX_DEPTH}

def preflight(raw, authorize):
    """Return parsed request, effective caps and monotonic acceptance deadline.

    Operation-specific reference, artifact, base64 and output limits must still
    be checked by the dispatcher; this function does not authorize a mutation.
    """
    started=time.monotonic()
    if not isinstance(raw,bytes) or len(raw)>MAX_PACKAGE: fail('RESOURCE_LIMIT','request bytes')
    request=parse(raw)
    required={'apiVersion','requestId','projectId','operation','deadlineMs','limits','payload'}
    if not isinstance(request,dict) or set(request)!=required: fail('INVALID_FORMAT','request fields')
    for key in ('requestId','projectId'):
        if not isinstance(request[key],str) or not ID.fullmatch(request[key]): fail('INVALID_FORMAT','request identity')
    limits=request['limits']
    if not isinstance(limits,dict) or set(limits)!=set(CAPS): fail('INVALID_FORMAT','limit fields')
    if type(request['deadlineMs']) is not int or not 0<=request['deadlineMs']<=2147483647: fail('INVALID_FORMAT','deadline')
    for value in limits.values():
        if type(value) is not int or not 0<=value<=2147483647: fail('INVALID_FORMAT','limit')
    if request['apiVersion']!='0.1': fail('UNSUPPORTED_VERSION','API version')
    if not callable(authorize) or not authorize(request['projectId']): fail('ACCESS_DENIED','project unavailable')
    effective={key:min(limits[key],cap) for key,cap in CAPS.items()}
    if len(raw)>effective['inputBytes']: fail('RESOURCE_LIMIT','input bytes')
    operation=request['operation']
    if not isinstance(operation,str): fail('INVALID_FORMAT','operation')
    if operation not in OPS: fail('UNSUPPORTED_FEATURE','operation')
    if not isinstance(request['payload'],dict) or set(request['payload'])!=set(OPS[operation]): fail('INVALID_FORMAT','operation payload fields')
    stack=[(request,0)]; count=0
    while stack:
        value,depth=stack.pop(); count+=1
        if count>effective['nodes'] or depth>effective['depth']: fail('RESOURCE_LIMIT','request nodes or depth')
        if isinstance(value,dict): stack.extend((v,depth+1) for v in value.values())
        elif isinstance(value,list): stack.extend((v,depth+1) for v in value)
    deadline=started+request['deadlineMs']/1000
    if time.monotonic()>=deadline: fail('CANCELLED','deadline')
    return request,effective,deadline
