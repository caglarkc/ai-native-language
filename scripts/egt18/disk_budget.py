"""Single-writer logical byte budget for the two EGT-18 asset directories."""
import os
from pathlib import Path
import stat
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
OWNED = [ROOT / '.agent-local/vz-b', ROOT / '.agent-local/vz-s']
CAP = 4 * 1024 ** 3
START_FREE = 6 * 1024 ** 3
OS_HEADROOM = 2 * 1024 ** 3


def usage():
    total = 0
    for root in OWNED:
        if not root.exists():
            continue
        for directory, names, files in os.walk(root, followlinks=False):
            for name in names + files:
                entry = Path(directory) / name
                info = entry.lstat()
                if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
                    total += info.st_size
    return total


def reserve(extra, minimum_free=OS_HEADROOM):
    if type(extra) is not int or extra < 0:
        raise ValueError('invalid reservation')
    available = os.statvfs(ROOT)
    free = available.f_bavail * available.f_frsize
    if usage() + extra > CAP or free < extra + minimum_free:
        raise ValueError('EGT-18 asset budget or filesystem headroom exceeded')


def archive_reservation(path):
    with tarfile.open(path, 'r:*') as archive:
        total = 0
        for member in archive:
            total += member.size if member.isfile() else len(member.linkname.encode()) if member.issym() else 0
            total += 4096
        return total


def tree_reservation(path):
    size = count = 0
    for directory, names, files in os.walk(path, followlinks=False):
        for name in names + files:
            info = (Path(directory) / name).lstat()
            if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
                size += info.st_size
            count += 1
    # Conservative newc headers/name padding and gzip incompressible overhead.
    return size + size // 50 + count * 4096 + 1024 * 1024


if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'start':
        reserve(0, START_FREE)
    elif mode == 'bytes':
        reserve(int(sys.argv[2]))
    elif mode == 'archive':
        reserve(archive_reservation(sys.argv[2]))
    elif mode == 'tree':
        reserve(tree_reservation(sys.argv[2]))
    else:
        raise SystemExit('unknown budget operation')
