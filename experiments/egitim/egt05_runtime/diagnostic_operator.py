"""CPU-only diagnostic components. No model, GPU, network or phase is started on import.

The matrix accepts an injected backend; the trusted live backend, approvals,
lease acquisition and operator CLI are NOT implemented here. Do not use this
module to authorize or run an actual diagnostic.
"""
import argparse
import hashlib
import json
from pathlib import Path
import runtime_safety as safety

FINAL_KEYS=("adapter_sha256","optimizer_sha256","scheduler_sha256","cpu_rng_sha256","cuda_rng_sha256","logits_sha256")
SEMANTIC_KEYS=("adapter","gradient","optimizer","scheduler","torch_rng","python_rng","numpy_rng","cuda_rng")

def make_bundle(repo, output):
    root=safety._root(repo)
    files={name:safety._sha(root/name) for name in safety.SOURCE_FILES}
    data=json.dumps({"schema":1,"files":files},sort_keys=True,separators=(",",":")).encode()
    path=Path(output)
    if not path.is_absolute() or path.parent.resolve()!=path.parent or path.is_symlink():
        raise ValueError("unsafe bundle destination")
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
    digest=hashlib.sha256(data).hexdigest()
    safety.verify_bundle(root,path,digest)
    return digest

def nested_prediction(outer_used, inner_used, reserve):
    if any(type(x) is not int or x<0 for x in (outer_used,inner_used,reserve)) or outer_used<inner_used:
        raise ValueError("unproven nested accounting")
    result=reserve+outer_used-inner_used
    if result<safety.MIN_RESERVE or outer_used+reserve>safety.DISK_CAP:
        raise ValueError("disk reserve")
    return result

def _hashes(value):
    return all(isinstance(x,str) and len(x)==64 and all(c in "0123456789abcdef" for c in x) for x in value)

def _phase(result, sidecar, name, profile, provenance):
    if not isinstance(result,dict) or result.get("phase")!=name or result.get("profile")!=profile:
        raise ValueError("phase profile")
    if any(result.get(k)!=v for k,v in provenance.items()):
        raise ValueError("phase provenance")
    if not isinstance(sidecar,dict) or not isinstance(sidecar.get("stages"),dict):
        raise ValueError("missing diagnostic")
    # A real backend must first authenticate the result, sidecar and file hashes.
    return sidecar["stages"]

def matrix(backend, profile, provenance, expected_order, clock, deadline_ns, close_reserve_ns, ledger):
    """Strict sequential fake-backend tested core; not a live admission gate."""
    if len(expected_order)!=15 or len(set(expected_order))!=15:
        raise ValueError("synthetic order")
    if type(deadline_ns) is not int or type(close_reserve_ns) is not int or close_reserve_ns<=0:
        raise ValueError("deadline")
    phase="admission"
    try:
        def run(name, slot):
            if clock()+close_reserve_ns>=deadline_ns:
                raise TimeoutError("allocation deadline")
            result,sidecar=backend.run(name,slot)
            if clock()+close_reserve_ns>=deadline_ns:
                raise TimeoutError("allocation deadline")
            stages=_phase(result,sidecar,name,profile,provenance)
            return result,stages
        phase="baseline_a"; a,sa=run("continuous","a")
        phase="baseline_b"; b,sb=run("continuous","b")
        if a.get("pid")==b.get("pid") or not a.get("process_nonce") or a.get("process_nonce")==b.get("process_nonce"):
            raise ValueError("baseline process identity")
        if a.get("global_step")!=4 or b.get("global_step")!=4 or a.get("sample_ids")!=expected_order or b.get("sample_ids")!=expected_order:
            raise ValueError("baseline stream")
        if any(not _hashes([a.get(k),b.get(k)]) or a[k]!=b[k] for k in FINAL_KEYS):
            raise ValueError("baseline final hash")
        for key in ("run_start","first_backward","step2"):
            if key not in sa or sa[key]!=sb.get(key):
                raise ValueError("baseline diagnostic mismatch")
        phase="split"; first,sfirst=run("split_first","a")
        if first.get("global_step")!=2 or first.get("sample_ids")!=expected_order[:8]:
            raise ValueError("split stream")
        for key in ("run_start","first_backward","step2"):
            if sfirst.get(key)!=sa.get(key):
                raise ValueError("split diagnostic mismatch")
        if not isinstance(sfirst.get("published"),dict) or not _hashes([sfirst["published"].get("manifest_sha256")]):
            raise ValueError("checkpoint manifest")
        phase="resume"; resumed,sresume=run("resume","a")
        if resumed.get("pid")==first.get("pid") or not resumed.get("process_nonce") or resumed.get("process_nonce")==first.get("process_nonce"):
            raise ValueError("resume process identity")
        if resumed.get("global_step")!=4 or resumed.get("sample_ids")!=expected_order[8:]:
            raise ValueError("resume stream")
        restore=sresume.get("restore_pre_forward")
        if not isinstance(restore,dict) or any(restore.get(k)!=sfirst["step2"].get(k) for k in SEMANTIC_KEYS):
            raise ValueError("restored semantic mismatch")
        backend.compare(a,first,resumed)
        return {"status":"complete"}
    except Exception:
        # No raw exception, source data, tensors, or paths in the ledger.
        ledger.record(phase,"failed")
        raise ValueError("diagnostic stopped") from None

def main():
    parser=argparse.ArgumentParser(description="Offline bundle preparation only")
    parser.add_argument("--repo",required=True)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    print(make_bundle(Path(args.repo),Path(args.output)))

if __name__=="__main__":
    main()
