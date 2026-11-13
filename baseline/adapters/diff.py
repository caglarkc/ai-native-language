"""Strict, fail-closed unified diff application to an isolated DEV source directory."""
import hashlib
import os
import re
import stat
from pathlib import Path

HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$')


def _source(root, name):
    p = root / name
    st = p.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError('source must be a regular unlinked file')
    return p.read_bytes()


def apply_diff(root, patch, allowlist, preimages):
    """Plan all edits before writing. Paths are single allowlisted names, hashes are mandatory."""
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError('invalid root')
    if not isinstance(patch, str) or len(patch.encode('utf-8')) > 1024 * 1024:
        raise ValueError('invalid patch size')
    lines = patch.splitlines(keepends=True)
    updates = {}
    i = 0
    while i < len(lines):
        if not lines[i].startswith('--- ') or i + 1 >= len(lines) or not lines[i+1].startswith('+++ '):
            raise ValueError('expected file headers')
        old, new = lines[i][4:].strip(), lines[i+1][4:].strip(); i += 2
        if old == '/dev/null':
            if not new.startswith('b/'):
                raise ValueError('invalid new file')
            name = new[2:]; creating = True
        else:
            if not old.startswith('a/') or new != 'b/' + old[2:]:
                raise ValueError('rename, deletion or invalid file header')
            name = old[2:]; creating = False
        if name not in allowlist or name in updates or name in ('.', '..') or '/' in name or '\\' in name or not name.endswith('.java'):
            raise ValueError('path not allowed')
        path = root / name
        if creating:
            if path.exists() or path.is_symlink() or preimages.get(name) != 'absent':
                raise ValueError('new source exists or preimage missing')
            source = b''
        else:
            source = _source(root, name)
            if hashlib.sha256(source).hexdigest() != preimages.get(name):
                raise ValueError('preimage mismatch')
        oldlines = source.decode('utf-8').splitlines(keepends=True)
        out = []; pos = 0; hunks = 0
        while i < len(lines) and lines[i].startswith('@@ '):
            match = HUNK.fullmatch(lines[i].rstrip('\n')); i += 1
            if not match:
                raise ValueError('invalid hunk header')
            a, ac, b, bc = match.groups(); a, b = int(a), int(b)
            ac, bc = int(ac or 1), int(bc or 1)
            start = a if ac == 0 else a - 1
            if start < pos or start > len(oldlines):
                raise ValueError('overlapping or invalid hunk')
            out.extend(oldlines[pos:start]); pos = start
            expected_new = b if bc == 0 else b - 1
            if expected_new != len(out):
                raise ValueError('new hunk position mismatch')
            used_old = used_new = 0
            while i < len(lines) and not lines[i].startswith('@@ ') and not lines[i].startswith('--- '):
                line = lines[i]; i += 1
                if not line or line[0] not in ' +-' or not line.endswith('\n'):
                    raise ValueError('unsupported hunk line')
                content = line[1:]
                if line[0] in ' -':
                    if pos >= len(oldlines) or oldlines[pos] != content:
                        raise ValueError('hunk context mismatch')
                    pos += 1; used_old += 1
                if line[0] in ' +':
                    out.append(content); used_new += 1
            if used_old != ac or used_new != bc:
                raise ValueError('hunk counts mismatch')
            hunks += 1
        if not hunks:
            raise ValueError('empty change')
        out.extend(oldlines[pos:]); updates[name] = ''.join(out).encode('utf-8')
    if not updates:
        raise ValueError('empty patch')
    # A caller must serialize access to this disposable directory; failed validation never writes.
    for name, data in updates.items():
        path = root / name
        if preimages[name] == 'absent':
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, 'wb') as f: f.write(data)
        else:
            fd = os.open(path, os.O_WRONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, 'wb') as f:
                f.write(data); f.truncate()
    return {name: hashlib.sha256(data).hexdigest() for name, data in updates.items()}
