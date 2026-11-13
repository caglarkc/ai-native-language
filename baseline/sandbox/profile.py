"""Experimental deny-default macOS policy; it is unusable until canaries pass."""
import json
from pathlib import Path


def _q(path):
    return json.dumps(str(Path(path).resolve()))


def profile(jdk, readable, scratch):
    jdk=Path(jdk).resolve(); scratch=Path(scratch).resolve()
    readable=[Path(x).resolve() for x in readable]
    if not (jdk/'bin/java').is_file() or not (jdk/'bin/javac').is_file():
        raise ValueError('actual JDK required')
    if any(x == scratch or scratch in x.parents or x in scratch.parents for x in readable):
        raise ValueError('scratch and inputs must not overlap')
    clauses=['(version 1)','(deny default)',
        '(allow process-exec (literal '+_q(jdk/'bin/java')+') (literal '+_q(jdk/'bin/javac')+'))',
        '(allow file-read* (subpath '+_q(jdk)+'))',
        '(allow file-read* (subpath "/System/Library") (subpath "/usr/lib") (subpath "/usr/share/icu"))',
        '(allow file-read* (literal "/dev/null") (literal "/dev/random") (literal "/dev/urandom"))',
        '(allow file-write* (literal "/dev/null"))',
        '(allow sysctl-read)',
        '(allow mach-lookup (global-name "com.apple.system.logger"))',
        '(allow file-read* file-write* (subpath '+_q(scratch)+'))']
    for p in readable: clauses.append('(allow file-read* (subpath '+_q(p)+'))')
    return '\n'.join(clauses)+'\n'
