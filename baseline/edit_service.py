"""Supervised DEV edit application. Does not compile/run generated Java."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from baseline.operations import validate
from baseline.workspace import stage

ROOT=Path(__file__).resolve().parents[1]
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home/bin/java'


def apply(task, arm, source, candidates, scratch, output, locators, budget, ledger, *, lst_classpath):
    if arm not in ('A','B'): raise ValueError('invalid arm')
    scratch=Path(scratch)
    if scratch.is_symlink() or not scratch.is_dir(): raise ValueError('invalid scratch')
    ops=validate(output,locators) if arm=='B' else None
    def invoke(command, component):
        result=budget.run(ledger,command,task=task,arm=arm,kind='tool',component=component)
        if result['status']!='completed' or result.get('global_status')!='completed':
            raise RuntimeError('edit worker failed or budget result unavailable')
    def request_file(content):
        fd,name=tempfile.mkstemp(prefix='edit-',dir=scratch)
        with os.fdopen(fd,'w',encoding='utf-8') as f: f.write(content); f.flush(); os.fsync(f.fileno())
        return Path(name)
    def edit(candidate, allowed, preimages):
        if arm=='A':
            req=request_file(json.dumps({'root':str(candidate.resolve()),'patch':output,'allowlist':sorted(allowed),'preimages':preimages}))
            try: invoke([sys.executable,'-m','baseline.diff_worker',str(req)],'diff_apply')
            finally: req.unlink(missing_ok=True)
            return
        for op in ops:
            if op['file'] not in allowed: raise ValueError('file is not allowed')
            path=candidate/op['file']
            if not path.is_file() or path.is_symlink(): raise ValueError('missing or unsafe source')
            # stage() operates on a private directory with no concurrent writer.
            before=hashlib.sha256(path.read_bytes()).hexdigest()
            snippet=request_file(op['snippet'])
            try:
                command=[str(JDK),'-cp',lst_classpath,'LstEdit',str(path),before,op['kind'],op['class'],op['method'],op['parameters'] or '',op['node_sha256'],str(snippet)]
                if op['kind']=='replace_statement': command.append(str(op['index']))
                invoke(command,'lst_apply')
            finally: snippet.unlink(missing_ok=True)
    return stage(task,source,candidates,edit)
