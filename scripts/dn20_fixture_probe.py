#!/usr/bin/env python3
"""DN20 fixture probe: read pinned DN23 blobs; do not execute fixture projects."""
import collections, hashlib, json, pathlib, subprocess, sys, time
FIXTURE_SHA="296636e47c6a557f1afaf2a926b5db9ceae46f6b"
STACK=32*1024*1024
CATEGORIES={"bytes","unicode","literals","editions","comments","items","macros","opaque","malformed","size"}
def git(path):
    return subprocess.check_output(["git","show",f"{FIXTURE_SHA}:{path}"])
source=git("tests/prust-fixtures/materialize.py")
namespace={"__name__":"dn23_materialize"}
exec(compile(source,"dn23/materialize.py","exec"),namespace)
paths=subprocess.check_output(["git","ls-tree","-r","--name-only",FIXTURE_SHA,"tests/prust-fixtures"],text=True).splitlines()
recipes=[p for p in paths if p.endswith("/input/recipe.json") and p.split("/")[2] in CATEGORIES]
results=[]
for path in recipes:
    recipe_bytes=git(path); recipe=json.loads(recipe_bytes); expect=json.loads(git(path.replace("/input/recipe.json","/expect.json")))
    namespace["validate"](recipe["entries"])
    edition=expect.get("edition",recipe.get("edition")); level=expect.get("level_expected")
    sources=[entry for entry in recipe["entries"] if entry["kind"]=="file" and bytes.fromhex(entry["path_hex"]).endswith(b".rs")]
    if not sources:
        results.append({"recipe":path,"status":"no_rust_source"})
    for entry in sources:
        data=namespace["content"](entry); digest=hashlib.sha256(data).hexdigest()
        item={"recipe":path,"recipe_sha256":hashlib.sha256(recipe_bytes).hexdigest(),"path_hex":entry["path_hex"],"sha256":digest,"edition":edition,"expected_level":level,"stack_bytes":STACK}
        if edition not in (2015,2018,2021,2024) or not isinstance(level,str): item.update(status="unclassified"); results.append(item); continue
        expected_digest=expect.get("source_sha256",expect.get("expected_sha256"))
        if len(sources)==1 and expected_digest and expected_digest != digest:
            item.update(status="fixture_digest_mismatch", expected_sha256=expected_digest); results.append(item); continue
        if level.startswith("L0"):
            item.update(status="expected_L0_not_tested"); results.append(item); continue
        if not level.startswith("L2"):
            item.update(status="expected_fallback_not_tested"); results.append(item); continue
        try: data.decode("utf-8")
        except UnicodeDecodeError:
            item.update(status="invalid_utf8_for_expected_L2"); results.append(item); continue
        start=time.monotonic()
        try:
            p=subprocess.run([sys.argv[1],str(edition),digest,str(STACK)],input=data,capture_output=True,timeout=60)
            item.update(status="L2_pass" if p.returncode==0 else "failed", exit_code=p.returncode, stdout=p.stdout.decode(errors="replace"), stderr=p.stderr.decode(errors="replace"))
        except subprocess.TimeoutExpired: item.update(status="timeout")
        item["seconds"]=round(time.monotonic()-start,6); results.append(item)
counts=collections.Counter(r["status"] for r in results)
summary={"subject_sha":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"fixture_sha":FIXTURE_SHA,"recipe_count":len(recipes),"source_count":len(results),"counts":dict(counts),"results":results}
pathlib.Path("dn20-fixture-results.json").write_text(json.dumps(summary,indent=2)+"\n")
print(json.dumps({k:v for k,v in summary.items() if k!="results"},indent=2))
sys.exit(1 if any(r["status"]!="L2_pass" for r in results) else 0)
