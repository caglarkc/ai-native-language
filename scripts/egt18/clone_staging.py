"""Darwin APFS clone-only transient image staging. No copying fallback."""
from contextlib import contextmanager
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

from disk_budget import CAP, START_FREE, usage

PHYSICAL_RESERVE = 64 * 1024 ** 2
MAX_OVERLAY = 1024 ** 2


def _available(path):
    s = os.statvfs(path)
    return s.f_bavail * s.f_frsize


def _is_apfs(path):
    if sys.platform != 'darwin':
        return False
    result = subprocess.run(['/bin/df', '-t', 'apfs', str(path)], capture_output=True, text=True, timeout=10)
    return result.returncode == 0 and len(result.stdout.splitlines()) == 2


def _clone_fd(source_fd, directory_fd, name):
    library = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
    fn = library.fclonefileat
    fn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    fn.restype = ctypes.c_int
    if fn(source_fd, directory_fd, os.fsencode(name), 8) != 0:  # CLONE_NOFOLLOW_ANY
        raise OSError(ctypes.get_errno(), 'fclonefileat failed')


def _hash_fd(fd, count):
    digest = hashlib.sha256()
    offset = 0
    while offset < count:
        data = os.pread(fd, min(1024 * 1024, count - offset), offset)
        if not data:
            raise ValueError('truncated image')
        digest.update(data)
        offset += len(data)
    return digest.hexdigest()


@contextmanager
def staged_clone(source, assets, overlay, trusted_sha):
    source, assets = Path(source), Path(assets)
    if not isinstance(overlay, bytes) or len(overlay) > MAX_OVERLAY:
        raise ValueError('overlay size')
    if not _is_apfs(assets):
        raise ValueError('APFS clone unavailable')
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    tmp = None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_dev != assets.stat().st_dev or _hash_fd(fd, info.st_size) != trusted_sha:
            raise ValueError('source identity')
        if usage() + info.st_size + len(overlay) > CAP or _available(assets) < START_FREE + PHYSICAL_RESERVE:
            raise ValueError('clone reservation')
        tmp = Path(tempfile.mkdtemp(prefix='trial-clone-', dir=assets))
        dirfd = os.open(tmp, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _clone_fd(fd, dirfd, 'image.gz')
            clonefd = os.open('image.gz', os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW, dir_fd=dirfd)
            try:
                cloned = os.fstat(clonefd)
                if not stat.S_ISREG(cloned.st_mode) or cloned.st_dev != info.st_dev or cloned.st_ino == info.st_ino or cloned.st_size != info.st_size or _hash_fd(clonefd, info.st_size) != trusted_sha:
                    raise ValueError('clone identity')
                view = memoryview(overlay)
                while view:
                    n = os.write(clonefd, view)
                    if n <= 0: raise OSError('short overlay write')
                    view = view[n:]
                os.fsync(clonefd)
                current = os.fstat(fd)
                identity = (info.st_dev, info.st_ino, info.st_size)
                if (current.st_dev, current.st_ino, current.st_size) != identity:
                    raise ValueError('source identity or size changed')
                if os.fstat(clonefd).st_size != info.st_size + len(overlay) or _hash_fd(clonefd, info.st_size) != trusted_sha or _hash_fd(fd, info.st_size) != trusted_sha:
                    raise ValueError('clone or source changed')
                current = os.fstat(fd)
                if (current.st_dev, current.st_ino, current.st_size) != identity:
                    raise ValueError('source identity or size changed')
                if usage() > CAP or _available(assets) < START_FREE:
                    raise ValueError('post-write budget')
            finally:
                os.close(clonefd)
        finally:
            os.close(dirfd)
        yield tmp / 'image.gz'
    finally:
        os.close(fd)
        if tmp is not None:
            shutil.rmtree(tmp)
