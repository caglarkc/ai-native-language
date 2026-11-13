#!/usr/bin/env python3
"""Independent DEV observer. Never pass this directory or its feedback to a model."""
import base64, os, secrets, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {
 'access': ('AccessPolicy.java',),
 'price': ('PriceCalculator.java','Checkout.java','Receipt.java'),
 'planner': ('DependencyPlanner.java',),
 'names': ('NameNormalizer.java','NameDisplay.java'),
}
CASES = {
 'access': {str(i): f'{str((i & 7)==7 and not (i & 8)).lower()}:{str(bool(i&1)).lower()}:{str(bool(i&2)).lower()}:{str(bool(i&4)).lower()}:{str(bool(i&8)).lower()}' for i in range(16)},
 'price': {'old':'301','checkout':'225','receipt':'301','zero':'301','full':'0','round':'201','empty':'0','low':'IllegalArgumentException','high':'IllegalArgumentException'},
 'planner': {'missing':'r','diamond':'c/a/b/r','unreachable':'a/r','cycle':'IllegalArgumentException','self':'IllegalArgumentException','other-root':'leaf/b/z/start','other-cycle':'IllegalArgumentException','other-missing':'solo'},
 'names': {'null':'[]','empty':'[]','unicode':'[i, i̇, z, é]','turkish-locale':'[i, i̇, z, é]','display':'alice, bob','display-null':'','alias':'[ B , a]|[a, b, z]'},
}
def evaluate(task, source, java_home, timeout=5):
    if task not in FILES: raise ValueError('unknown task')
    source=Path(source).resolve(); jdk=Path(java_home)
    sources=[]
    for name in FILES[task]:
        p=source/name
        if p.is_symlink() or not p.is_file(): raise ValueError('missing or symlink source: '+name)
        sources.append(str(p))
    # Only these source files are compiled; project-supplied processors and dependencies are excluded.
    with tempfile.TemporaryDirectory(prefix='f03-oracle-', dir=ROOT) as tmp:
        out=Path(tmp)/'classes'; out.mkdir()
        empty=Path(tmp)/'empty'; empty.mkdir()
        java=str(jdk/'bin/java'); javac=str(jdk/'bin/javac')
        env={k:v for k,v in os.environ.items() if k not in ('CLASSPATH','JAVA_TOOL_OPTIONS','JDK_JAVA_OPTIONS','_JAVA_OPTIONS','HOME')}
        comp=subprocess.run([javac,'-proc:none','--release','21','-encoding','UTF-8','-classpath',str(empty),'-d',str(out),*sources,str(ROOT/'oracles'/task/'Probe.java'),str(ROOT/'oracles'/'Launcher.java')],capture_output=True,text=True,timeout=30,env=env)
        if comp.returncode: return {'status':'compile_failure','results':{},'detail':comp.stderr}
        results={}
        for case,expected in CASES[task].items():
            nonce=secrets.token_hex(24)
            try:
                p=subprocess.run([java,'-Duser.home='+tmp,'-Djava.io.tmpdir='+tmp,'-cp',str(out),'Launcher',nonce,case],capture_output=True,timeout=timeout,env=env)
                prefix=(nonce+':'+case+':').encode()
                lines=p.stdout.splitlines()
                actual=None
                if p.returncode == 0 and len(lines)==1 and lines[0].startswith(prefix):
                    try: actual=base64.b64decode(lines[0][len(prefix):],validate=True).decode('utf-8')
                    except (ValueError,UnicodeDecodeError): pass
                results[case]={'pass':actual==expected,'actual':actual,'exit':p.returncode}
            except subprocess.TimeoutExpired:
                results[case]={'pass':False,'actual':None,'exit':'timeout'}
        return {'status':'pass' if len(results)==len(CASES[task]) and all(x['pass'] for x in results.values()) else 'fail','results':results}
if __name__ == '__main__':
    import json
    if len(sys.argv)!=4: raise SystemExit('usage: controller.py TASK SOURCE_DIR JAVA_HOME')
    result=evaluate(*sys.argv[1:]); print(json.dumps(result,ensure_ascii=False,indent=2)); raise SystemExit(0 if result['status']=='pass' else 1)
