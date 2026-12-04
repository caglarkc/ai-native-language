"""Bound P/0.2 package, revision-checked in-memory editing and target export.

This object is process-local: reopening a package does not restore the edit
ledger, history, source provenance, or crash guarantees.
"""
import copy
from .package_v02 import read_package, write_package
from .transactions_v02 import MemoryProject
from .targets_v02 import emit_bound


class BoundProject:
    def __init__(self,package,core,artifacts):
        self._core=copy.deepcopy(core)
        self._artifacts=copy.deepcopy(artifacts)
        loaded=read_package(package,self._core,self._artifacts)
        self._manifest=copy.deepcopy(loaded['manifest'])
        self._project=MemoryProject(loaded['program'])

    def snapshot(self): return self._project.snapshot()

    def apply(self,transaction_id,expected_revision,edits):
        return self._project.apply(transaction_id,expected_revision,edits)

    def rollback(self,transaction_id,expected_revision,target_revision):
        return self._project.rollback(transaction_id,expected_revision,target_revision)

    def package(self):
        return write_package(self.snapshot(),self._manifest,self._core,self._artifacts)

    def emit(self,target,*,runtime_artifact=None):
        return emit_bound(self.snapshot(),target,self._manifest,self._core,self._artifacts,runtime_artifact=runtime_artifact)


class BoundDurableProject:
    """Experimental WAL-backed P/0.2 project with persisted bundle binding.

    The existing WAL governs edits, replay and transaction IDs; binding metadata
    persists the exact core and manifest. Supplied dependency bytes are checked
    on every open. This does not establish crash, disk-full or network FS safety.
    """
    def __init__(self,directory,core,artifacts,*,initial_package=None):
        import fcntl
        import hashlib
        import os
        from pathlib import Path
        from .bundle import resolve
        from .codec import canonical, parse, fail
        from .store import DurableProject

        self._core=copy.deepcopy(core);self._artifacts=copy.deepcopy(artifacts)
        path=Path(directory);path.mkdir(mode=0o700,parents=True,exist_ok=True)
        binding_path=path/'binding-v02.json';wal_path=path/'decisions.wal'
        with open(path/'binding.lock','a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            if initial_package is not None:
                loaded=read_package(initial_package,self._core,self._artifacts)
                record={'format':'0.1','semantic':'0.2','core':self._core,'manifest':loaded['manifest'],
                        'programId':loaded['program']['programId'],'initialPackageHash':hashlib.sha256(initial_package).hexdigest()}
                raw=canonical(record)
                if binding_path.exists():
                    if wal_path.exists(): fail('CONFLICT','bound project already exists')
                    if binding_path.read_bytes()!=raw: fail('INCOMPATIBLE_BUNDLE','incomplete project binding differs')
                else:
                    if wal_path.exists(): fail('CONFLICT','unbound project already exists')
                    fd=os.open(binding_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                    try:
                        offset=0
                        while offset<len(raw):
                            count=os.write(fd,raw[offset:])
                            if count<=0: raise OSError('short binding write')
                            offset+=count
                        os.fsync(fd)
                    finally: os.close(fd)
                    fd=os.open(path,os.O_RDONLY)
                    try: os.fsync(fd)
                    finally: os.close(fd)
                self._project=DurableProject(path,initial=loaded['program'],semantic='0.2')
            else:
                if not binding_path.exists(): fail('INVALID_PROGRAM','bound project does not exist')
                with open(binding_path,'rb') as stream: raw=stream.read(1024*1024+1)
                if len(raw)>1024*1024: fail('RESOURCE_LIMIT','binding size')
                record=parse(raw)
                if not isinstance(record,dict) or set(record)!={'format','semantic','core','manifest','programId','initialPackageHash'} or record['format']!='0.1' or record['semantic']!='0.2': fail('INTEGRITY_FAILURE','project binding')
                if record['core']!=self._core: fail('INCOMPATIBLE_BUNDLE','project core')
                resolve(record['manifest'],self._core,self._artifacts,supported_semantic=('0.2',))
                self._project=DurableProject(path,semantic='0.2')
                if self._project.semantic!='0.2' or self._project.snapshot()['programId']!=record['programId']: fail('INTEGRITY_FAILURE','project identity')
            self._manifest=copy.deepcopy(record['manifest'])

    def snapshot(self): return self._project.snapshot()
    def apply(self,transaction_id,expected_revision,edits): return self._project.apply(transaction_id,expected_revision,edits)
    def rollback(self,transaction_id,expected_revision,target_revision): return self._project.rollback(transaction_id,expected_revision,target_revision)
    def recover_partial(self): return self._project.recover_partial()

    def _checked_snapshot(self,expected_revision):
        from .codec import fail
        snapshot=self.snapshot()
        if expected_revision is not None and snapshot['revision']!=expected_revision: fail('STALE_REVISION','revision changed')
        return snapshot

    def package(self,*,expected_revision=None):
        return write_package(self._checked_snapshot(expected_revision),self._manifest,self._core,self._artifacts)

    def emit(self,target,*,runtime_artifact=None,expected_revision=None):
        return emit_bound(self._checked_snapshot(expected_revision),target,self._manifest,self._core,self._artifacts,runtime_artifact=runtime_artifact)


def review_javascript_edit(program, request, edits, transaction_id):
    """Stage a structured P/0.2 edit and return a review, without mutating input.

    The request is context only: a caller must supply the structured edits. This
    process-local preview does not provide a durable transaction history.
    """
    import difflib
    from .codec import fail
    from .transactions import digest
    from .targets_v02 import emit_source

    if not isinstance(request,str) or not request.strip() or len(request.encode('utf-8'))>16384:
        fail('INVALID_FORMAT','request must be nonempty and at most 16384 UTF-8 bytes')
    project=MemoryProject(program)
    before=project.snapshot()
    candidate=project.apply(transaction_id,before['revision'],edits)
    old_source=emit_source(before,'javascript')
    new_source=emit_source(candidate,'javascript')
    changes=''.join(difflib.unified_diff(old_source.splitlines(keepends=True),new_source.splitlines(keepends=True),fromfile='before.js',tofile='proposed.js'))
    return {'format':'javascript-edit-review-v02','request':request,'requestInterpretation':'external-structured-edits',
            'baseRevision':before['revision'],'baseHash':digest(before),'transactionId':transaction_id,
            'edits':copy.deepcopy(edits),'candidate':candidate,'candidateHash':digest(candidate),
            'javascript':new_source,'javascriptDiff':changes,'status':'unverified'}


def accept_javascript_review(program, review):
    """Recheck an explicitly accepted preview against its original P snapshot."""
    from .codec import fail
    from .transactions import digest
    if not isinstance(review,dict) or set(review)!={'format','request','requestInterpretation','baseRevision','baseHash','transactionId','edits','candidate','candidateHash','javascript','javascriptDiff','status'} or review['format']!='javascript-edit-review-v02' or review['requestInterpretation']!='external-structured-edits' or review['status']!='unverified':
        fail('INVALID_FORMAT','JavaScript edit review')
    if not isinstance(program,dict): fail('INVALID_FORMAT','review base program')
    if program.get('revision')!=review['baseRevision'] or digest(program)!=review['baseHash']:
        fail('STALE_REVISION','review base changed')
    checked=review_javascript_edit(program,review['request'],review['edits'],review['transactionId'])
    candidate=copy.deepcopy(review['candidate'])
    if not isinstance(candidate,dict) or digest(candidate)!=review['candidateHash']:
        fail('INTEGRITY_FAILURE','review candidate changed')
    from .transactions_v02 import identities
    revision=candidate.get('revision')
    without_revision=copy.deepcopy(candidate);without_revision.pop('revision',None)
    if revision in identities(program) or revision in identities(without_revision):
        fail('INTEGRITY_FAILURE','review revision reused')
    normalized=copy.deepcopy(candidate);normalized['revision']=checked['candidate']['revision']
    if normalized!=checked['candidate'] or review['javascript']!=checked['javascript'] or review['javascriptDiff']!=checked['javascriptDiff']:
        fail('INTEGRITY_FAILURE','review does not match edit or JavaScript')
    from .schema_v02 import validate
    validate(candidate)
    return candidate


def javascript_edit_provider_request(program, request):
    """Build a JSON-only proposal request for a caller-supplied model provider."""
    from .codec import canonical, fail
    from .transactions import digest
    if not isinstance(request,str) or not request.strip() or len(request.encode('utf-8'))>16384:
        fail('INVALID_FORMAT','request must be nonempty and at most 16384 UTF-8 bytes')
    snapshot=MemoryProject(program).snapshot()
    packet={'format':'p02-javascript-edit-request-v1','request':request,'baseRevision':snapshot['revision'],
            'baseHash':digest(snapshot),'program':snapshot,
            'instructions':('Return JSON with exactly baseRevision, baseHash, and one of program, edits, or unsupported. '
              'For program return a complete P/0.2 graph with the original programId and revision. '
              'For edits return an ordered nonempty array of objects with exactly kind, target, expectedHash, payload. '
              'Each expectedHash is SHA-256 of the canonical JSON of the target immediately before that edit; '
              'later edits see earlier edits. Root edits target programId and hash the entire current program. '
              'Preserve unrelated behavior and use valid P/0.2 instructions and nonzero unique 32-digit lowercase hexadecimal IDs. '
              'Do not return JavaScript or Markdown. If unsupported, use unsupported with a nonempty explanation; do not guess.'),
            'operationHints':{'scope':'Partial reference only; unsupported or unknown operations must not be guessed. IDs are unique across the program and references must already be in scope.',
              'input':{'shape':{'op':'input','id':'ID','type':{'kind':'i32'}},'meaning':'Top-level input in declaration order.'},
              'integerConstant':{'shape':{'op':'const','id':'ID','type':{'kind':'i32'},'value':'7'},'meaning':'i32 and i64 constants use decimal strings.'},
              'booleanConstant':{'shape':{'op':'const','id':'ID','type':{'kind':'bool'},'value':True},'meaning':'Boolean constants use JSON true or false.'},
              'integerBinary':{'shape':{'op':'add','id':'ID','left':'LEFT_ID','right':'RIGHT_ID'},'meaning':'add, sub and mul require matching integer operands; the result has the same type.'},
              'comparison':{'shape':{'op':'lt','id':'ID','left':'LEFT_ID','right':'RIGHT_ID'},'meaning':'lt compares matching integers; eq compares matching supported non-f64 types. Both return bool. For f64 use f64Eq, f64Lt, f64Le, f64Gt or f64Ge.'},
              'booleanNot':{'shape':{'op':'not','id':'ID','value':'BOOL_ID'},'meaning':'Negates a bool and returns bool.'},
              'textConstant':{'shape':{'op':'text','id':'ID','units':[72,105]},'meaning':'Text is an array of UTF-16 code units; this example is Hi.'},
              'numberConstant':{'shape':{'op':'f64','id':'ID','bits':'3ff0000000000000'},'meaning':'The bits field is 16 lowercase hexadecimal IEEE 754 binary64 digits; this example is 1.'},
              'numberBinary':{'shape':{'op':'f64Add','id':'ID','left':'LEFT_ID','right':'RIGHT_ID'},'meaning':'f64Add, f64Sub and f64Mul require f64 operands and return f64; f64DivIEEE models IEEE division.'},
              'conditional':{'shape':{'op':'if','condition':'BOOL_ID','then':[],'else':[]},'meaning':'Condition references a bool. Each branch is a region with its own local bindings; branch-local IDs do not escape the branch.'},
              'return':{'shape':{'op':'return','value':'VALUE_ID'},'meaning':'Return the referenced value; no id is assigned to this instruction.'},
              'returnUnit':{'shape':{'op':'returnUnit'},'meaning':'Return without a value.'}},
            'editKinds':{'replaceProgram':'target programId; payload {program}; must be the only edit',
              'insertRootInstruction':'target programId; payload {index,instruction}', 'replaceRootInstruction':'target programId; payload {index,instruction}',
              'deleteRootInstruction':'target programId; payload {index}', 'replaceClass':'target class id; payload {class}',
              'replaceBlockTerminator':'target block id; payload {term}', 'insertBlockInstruction':'target block id; payload {index,instruction}',
              'replaceBlockInstruction':'target block id; payload {index,instruction}', 'deleteBlockInstruction':'target block id; payload {index}',
              'replaceInstruction':'target instruction id; payload {instruction}', 'deleteInstruction':'target instruction id; payload {}',
              'insertBeforeInstruction':'target instruction id; payload {instruction}', 'insertAfterInstruction':'target instruction id; payload {instruction}'}}
    if len(canonical(packet))>1024*1024: fail('RESOURCE_LIMIT','provider request size')
    return packet


def review_javascript_proposal(program, request, response, transaction_id):
    """Validate an untrusted provider response and create a review, never apply it."""
    from .codec import canonical, fail
    from .transactions import digest
    packet=javascript_edit_provider_request(program,request)
    if not isinstance(response,dict) or set(response) not in ({'baseRevision','baseHash','program'},{'baseRevision','baseHash','edits'},{'baseRevision','baseHash','unsupported'}):
        fail('INVALID_FORMAT','provider proposal fields')
    if len(canonical(response))>1024*1024: fail('RESOURCE_LIMIT','provider proposal size')
    if response['baseRevision']!=packet['baseRevision'] or response['baseHash']!=packet['baseHash']:
        fail('STALE_REVISION','provider proposal base changed')
    if 'unsupported' in response:
        if not isinstance(response['unsupported'],str) or not response['unsupported'].strip() or len(response['unsupported'].encode('utf-8'))>4096: fail('INVALID_FORMAT','provider unsupported response')
        fail('UNSUPPORTED_FEATURE','provider could not produce a proposal: '+response['unsupported'].strip())
    if 'edits' in response:
        edits=copy.deepcopy(response['edits'])
    else:
        edits=[{'kind':'replaceProgram','target':program['programId'],'expectedHash':digest(program),
                'payload':{'program':copy.deepcopy(response['program'])}}]
    return review_javascript_edit(program,request,edits,transaction_id)


def request_javascript_proposal(program, request, provider, transaction_id):
    """Call an injected JSON provider once; validation and review are mandatory.

    The provider receives a fresh request object and returns a proposal object.
    No built-in endpoint, model download, retries, or automatic acceptance occurs.
    """
    from .codec import fail
    if not callable(provider): fail('INVALID_FORMAT','provider must be callable')
    packet=javascript_edit_provider_request(program,request)
    response=provider(copy.deepcopy(packet))
    return review_javascript_proposal(program,request,response,transaction_id)


def local_mlx_javascript_review(program, request, transaction_id, *, model_path, manifest_path, python_path, max_tokens=512, timeout_seconds=50):
    """Use a hash-verified local MLX model once; never fetch or apply a proposal."""
    import hashlib
    import json
    import os
    from pathlib import Path
    import subprocess
    from .codec import canonical, fail, parse

    if type(max_tokens) is not int or not 1<=max_tokens<=2048 or type(timeout_seconds) is not int or not 1<=timeout_seconds<=50:
        fail('INVALID_FORMAT','local provider limits')
    model=Path(model_path).resolve(strict=True);python=Path(python_path).absolute()
    if not model.is_dir() or not python.is_file() or not os.access(python,os.X_OK): fail('INVALID_FORMAT','local model or Python path')
    def read_manifest(path):
        data=path.read_bytes()
        if len(data)>1024*1024: fail('RESOURCE_LIMIT','model manifest size')
        try: return json.loads(data)
        except (ValueError,UnicodeError): fail('INVALID_FORMAT','model manifest JSON')
    manifest=read_manifest(Path(manifest_path))
    if not isinstance(manifest,dict) or manifest.get('repo')!='Qwen/Qwen3-0.6B' or manifest.get('revision')!='c1899de289a04d12100db370d81485cdf75e47ca' or not isinstance(manifest.get('files'),list):
        fail('INCOMPATIBLE_BUNDLE','unsupported local model manifest')
    reference=read_manifest(Path(__file__).resolve().parent.parent/'docs/evidence/F01-T03/model-0.6b-manifest.json')
    expected={'LICENSE','config.json','generation_config.json','model.safetensors','tokenizer.json','tokenizer_config.json','vocab.json','merges.txt'}
    records={}
    for item in manifest['files']:
        if not isinstance(item,dict) or not isinstance(item.get('file'),str) or item['file'] in records: fail('INVALID_FORMAT','model manifest files')
        records[item['file']]=item
    if not expected.issubset(records): fail('INCOMPATIBLE_BUNDLE','local model files missing')
    reference_records={item['file']:item for item in reference['files']}
    for name in sorted(expected):
        item=records[name];path=model/name
        expected_item=reference_records.get(name)
        if expected_item is None or item.get('sha256')!=expected_item.get('sha256') or item.get('size')!=expected_item.get('size'): fail('INCOMPATIBLE_BUNDLE','model manifest differs from pinned record')
        if path.is_symlink() or not path.is_file() or path.stat().st_size!=item.get('size'): fail('INTEGRITY_FAILURE','local model file')
        h=hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''): h.update(chunk)
        if h.hexdigest()!=item.get('sha256'): fail('INTEGRITY_FAILURE','local model hash')
    packet=javascript_edit_provider_request(program,request)
    if len(canonical(packet))>32768: fail('RESOURCE_LIMIT','local model prompt size')
    env=os.environ.copy();env.update({'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_DATASETS_OFFLINE':'1','TOKENIZERS_PARALLELISM':'false','PYTHONDONTWRITEBYTECODE':'1'})
    worker=Path(__file__).with_name('local_mlx_provider_v02.py')
    try:
        result=subprocess.run([str(python),str(worker),str(model),str(max_tokens)],input=canonical(packet),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout_seconds,env=env,check=False)
    except subprocess.TimeoutExpired: fail('RESOURCE_LIMIT','local model timed out')
    except OSError: fail('UNSUPPORTED_FEATURE','local model runtime unavailable')
    if result.returncode!=0: fail('UNSUPPORTED_FEATURE','local model inference failed')
    if len(result.stdout)>1024*1024: fail('RESOURCE_LIMIT','local model response size')
    try: response=parse(result.stdout)
    except Exception: fail('INVALID_FORMAT','local model returned invalid JSON')
    return review_javascript_proposal(program,request,response,transaction_id)
