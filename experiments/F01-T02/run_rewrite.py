#!/usr/bin/env python3
"""Research-only LST parse/print and missing-type check on a pinned local classpath."""
import json, os, subprocess, time
from pathlib import Path
root=Path(__file__).resolve().parents[2]; exp=root/'experiments/F01-T02'; work=root/'.agent-local/f01-t02/run-javac'; jdk=Path(os.environ['F01_JAVA_HOME']); m2=root/'.agent-local/f01-t02/m2'; classes=root/'.agent-local/f01-t02/rewrite-classes';classes.mkdir(parents=True,exist_ok=True)
selected=json.loads((root/'docs/evidence/F01-T02/classpath.json').read_text())['selected']; cp=os.pathsep.join(str(m2/(s.replace(':','-')+'.jar')) for s in selected);records=[]
def run(name,args,code):
 start=time.monotonic();p=subprocess.run([str(x) for x in args],capture_output=True,text=True,timeout=60);records.append({'name':name,'returncode':p.returncode,'expected_returncode':code,'wall_seconds':round(time.monotonic()-start,6),'stdout':p.stdout.replace(str(root),'<repo>'),'stderr':p.stderr.replace(str(root),'<repo>')})
 if p.returncode!=code:raise RuntimeError(name)
 return p.stdout,p.stderr
def fixture_accepts(out):
    """Bounded fixture verdict, not a general Java binding validator."""
    required=('parameters=[java.lang.String]', 'parameters=[int]', 'return=java.lang.String,parameters=[java.util.List<java.lang.String>]')
    return out.count('PRINT_EQUAL ') == 2 and all(value in out for value in required) and 'CALL choose => null' not in out
try:
 run('compile_probe',[jdk/'bin/javac','--release','21','-encoding','UTF-8','-proc:none','-cp',cp,'-d',classes,exp/'RewriteProbe.java'],0)
 src=[exp/'fixture/src/demo/Main.java',exp/'fixture/src/demo/Helper.java'];base=[jdk/'bin/java','-cp',cp+os.pathsep+str(classes),'RewriteProbe',*src]
 out,_=run('parse_print_and_bind',[*base,work/'dependency.jar'],0)
 for value in ('parameters=[java.lang.String]','parameters=[int]','return=java.lang.String,parameters=[java.util.List<java.lang.String>]'):
  if value not in out:raise AssertionError('missing type oracle: '+value)
 if not fixture_accepts(out): raise AssertionError('fixture acceptance rejects valid output')
 records[-1]['fixture_acceptance']='accepted'
 out,_=run('missing_dependency',[*base,work/'missing.jar'],0)
 if out.count('CALL choose => null')!=2:raise AssertionError('missing unresolved binding signal')
 if fixture_accepts(out):raise AssertionError('fixture acceptance failed to reject unresolved bindings')
 records[-1]['fixture_acceptance']='rejected'
 records[-1]['interpretation']='parser prints LST and exits zero; fixture-specific acceptance rejects unresolved bindings, not a parser rejection'
 _,err=run('malformed',[jdk/'bin/java','-cp',cp+os.pathsep+str(classes),'RewriteProbe',work/'Broken.java',src[1],work/'dependency.jar'],1)
 if 'ParseError' not in err:raise AssertionError('missing ParseError')
finally:
 (root/'.agent-local/f01-t02/rewrite-run.json').write_text(json.dumps({'records':records},ensure_ascii=False,indent=2)+'\n')
print('PASS: compile, byte-preserving parse/print, type bindings, unresolved type detection, malformed ParseError')
