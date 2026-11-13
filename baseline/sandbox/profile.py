"""Experimental deny-default macOS policy; unusable until independent review."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
TASK_ROOT=ROOT/'.agent-local/f03-t04'
JDK=ROOT/'.agent-local/f01-t02/jdk-21.0.13+9/Contents/Home'


def _q(path):
    return json.dumps(str(Path(path).resolve()))


def _task_dir(path):
    p=Path(path)
    if not p.is_absolute() or TASK_ROOT.is_symlink() or not TASK_ROOT.is_dir() or p.is_symlink() or not p.is_dir():
        raise ValueError('invalid task directory')
    resolved=p.resolve(strict=True)
    if p!=resolved or not resolved.is_relative_to(TASK_ROOT.resolve(strict=True)):
        raise ValueError('task directory escapes or contains a symlink')
    return resolved


def profile(jdk, readable, scratch):
    jdk=Path(jdk)
    if Path.cwd().resolve()!=ROOT or not jdk.is_absolute() or jdk!=JDK or jdk.is_symlink() or not (jdk/'bin/java').is_file() or not (jdk/'bin/javac').is_file():
        raise ValueError('pinned JDK and repository working directory required')
    scratch=_task_dir(scratch)
    if not isinstance(readable,(list,tuple)) or not readable: raise ValueError('readable inputs required')
    readable=[_task_dir(x) for x in readable]
    if any(x == scratch or scratch in x.parents or x in scratch.parents for x in readable):
        raise ValueError('scratch and inputs must not overlap')
    clauses=['(version 1)','(deny default)',
        '(allow process-exec (literal '+_q(jdk/'bin/java')+') (literal '+_q(jdk/'bin/javac')+'))',
        '(allow file-read* (subpath '+_q(jdk)+'))',
        '(allow file-read* (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share/icu"))',
        '(allow file-read* (literal "/dev/null") (literal "/dev/random") (literal "/dev/urandom"))',
        '(allow file-write* (literal "/dev/null"))',
        '(allow file-read-data (literal "/"))',
        '(allow sysctl-read (sysctl-name-prefix "hw.") (sysctl-name-prefix "vm."))',
        '(allow mach-lookup (global-name "com.apple.system.logger") (global-name "com.apple.system.opendirectoryd.libinfo"))',
        '(allow file-read* file-write* (subpath '+_q(scratch)+'))']
    for p in readable: clauses.append('(allow file-read* (subpath '+_q(p)+'))')
    ancestors=set()
    for p in [jdk,scratch,ROOT,*readable]: ancestors.update(p.parents)
    clauses.append('(allow file-read-metadata '+' '.join('(literal '+_q(p)+')' for p in sorted(ancestors))+')')
    return '\n'.join(clauses)+'\n'
