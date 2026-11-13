"""Budgeted DEV source inspection and equal-context preparation."""
import os
from pathlib import Path
import sys
import tempfile
from baseline.context import context,inspect_records
from baseline.inputs import FILES,model_input
from baseline.edit_service import JDK, ROOT
from baseline.integrity_worker import TASK_ROOT


def prepare(task,arm,source,scratch,budget,ledger,*,lst_classpath):
    if task not in FILES or arm not in ('A','B'): raise ValueError('invalid task/arm')
    source=Path(source); scratch=Path(scratch)
    if (source.is_symlink() or scratch.is_symlink() or not scratch.is_dir()
            or not scratch.resolve().is_relative_to(TASK_ROOT.resolve())
            or not budget.root.is_relative_to(TASK_ROOT.resolve()) or not ledger.path.is_relative_to(TASK_ROOT.resolve())):
        raise ValueError('artifacts and budget must stay in task storage')
    if not (source.resolve()==(ROOT/'baseline/dev'/task).resolve() or source.resolve().is_relative_to(TASK_ROOT.resolve())):
        raise ValueError('source outside DEV task')
    before=model_input(task,source); outputs={}
    for name in FILES[task]:
        fd,outname=tempfile.mkstemp(prefix='inspection-',dir=scratch); os.close(fd); os.unlink(outname)
        path=Path(outname)
        try:
            command=[sys.executable,'-m','baseline.inspect_worker',str(JDK),lst_classpath,str(source/name),str(path)]
            result=budget.run(ledger,command,task=task,arm=arm,kind='tool',component='lst_inspect')
            if result['status']!='completed' or result.get('global_status')!='completed': raise RuntimeError('inspection failed')
            if path.is_symlink() or path.stat().st_nlink!=1 or path.stat().st_size>1048576: raise ValueError('unsafe inspection output')
            outputs[name]=path.read_text(encoding='utf-8')
        finally: path.unlink(missing_ok=True)
    if before!=model_input(task,source): raise RuntimeError('DEV input changed during inspection')
    locators=inspect_records(task,outputs)
    messages=context(task,source,locators,arm)
    # Fail if model-visible bytes changed between inspection and message assembly.
    if before!=model_input(task,source): raise RuntimeError('DEV input changed during context assembly')
    return messages,locators
