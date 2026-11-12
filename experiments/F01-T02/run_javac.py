#!/usr/bin/env python3
"""Local javac-only research spike; JDK path must be explicitly provided."""
import json, os, subprocess, time
from pathlib import Path

root=Path(__file__).resolve().parents[2]
exp=root/'experiments/F01-T02'
jdk=Path(os.environ['F01_JAVA_HOME'])
work=root/'.agent-local/f01-t02/run-javac'
work.mkdir(parents=True,exist_ok=True)
records=[]
def run(name,args,expected):
    start=time.monotonic(); p=subprocess.run([str(x) for x in args],text=True,capture_output=True,timeout=60)
    records.append({'name':name,'command':[str(x).replace(str(root),'<repo>').replace(str(jdk),'<jdk>') for x in args], 'returncode':p.returncode,'expected_returncode':expected,'wall_seconds':round(time.monotonic()-start,6),'stdout':p.stdout,'stderr':p.stderr})
    if p.returncode != expected: raise RuntimeError(name)
    return p.stdout,p.stderr
bin=jdk/'bin'
try:
    classes=work/'classes'; dep=work/'dep'; compiled=work/'compiled'
    for x in (classes,dep,compiled): x.mkdir(exist_ok=True)
    run('compile_dependency',[bin/'javac','--release','21','-encoding','UTF-8','-d',dep,exp/'fixture/dependency/lib/Picker.java'],0)
    jar=work/'dependency.jar';run('jar',[bin/'jar','--create','--file',jar,'-C',dep,'.'],0)
    run('compile_probe',[bin/'javac','--release','21','-encoding','UTF-8','-d',classes,exp/'JavacProbe.java'],0)
    src=[exp/'fixture/src/demo/Main.java',exp/'fixture/src/demo/Helper.java']
    base=[bin/'java','-cp',classes,'JavacProbe',*src]
    out,_=run('bindings',[*base,jar],0)
    for x in ('choose(java.lang.String) :: java.lang.String','<T>first(java.util.List<T>) :: java.lang.String','choose(int) :: java.lang.String','SHADOW shadow => LOCAL_VARIABLE','SHADOW Main.shadow => FIELD'):
        if x not in out: raise AssertionError('oracle missing: '+x)
    run('compile_fixture',[bin/'javac','--release','21','-encoding','UTF-8','-cp',jar,'-d',compiled,*src],0)
    out,_=run('behavior',[bin/'java','-cp',str(compiled)+os.pathsep+str(jar),'demo.Main'],0)
    if out.strip()!='s:İstanbul/i:7': raise AssertionError('behavior oracle')
    _,err=run('missing_dependency',[*base,work/'missing.jar'],2)
    if 'compiler.err.doesnt.exist' not in err: raise AssertionError('missing dependency diagnostic')
    broken=work/'Broken.java';broken.write_text('package demo; class Broken { void f( }',encoding='utf8')
    _,err=run('malformed',[bin/'java','-cp',classes,'JavacProbe',broken,src[1],jar],2)
    if 'compiler.err.' not in err: raise AssertionError('missing malformed diagnostic')
finally:
    (work/'run.json').write_text(json.dumps({'records':records},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'result':'PASS','checks':len(records),'records':records},ensure_ascii=False,indent=2))
