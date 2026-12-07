import contextlib
import hashlib
import json
import os
from pathlib import Path
import uuid
from ..config import OUTPUT


def path(value):
    value = Path(value).resolve()
    # Only the prospective run and isolated test runs are writable by this package.
    allowed = (OUTPUT/'prospective_30d', OUTPUT/'test_tmp')
    if not any(value.is_relative_to(p.resolve()) for p in allowed):
        raise ValueError('Prospective writes must stay within its own run/test directory')
    return value


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def read(value):
    return json.loads(Path(value).read_text(encoding='utf-8'))


def publish(target,value):
    """Atomic no-overwrite publication; a crash can leave only an unused temp file."""
    target = path(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    temp = path(target.parent/('.pending-'+uuid.uuid4().hex))
    try:
        with temp.open('x',encoding='utf-8') as f:
            json.dump(value,f,indent=2,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        if os.name == 'nt':
            os.rename(temp,target)  # Windows rename is atomic and refuses replacement
        else:
            os.link(temp,target)  # POSIX link atomically refuses an existing destination
    finally:
        if temp.exists():
            temp.unlink()


@contextlib.contextmanager
def lock(root):
    """Kernel-owned lock: an exited process cannot leave a stale held lock."""
    target = path(Path(root)/'checkpoints/runner.lock')
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('a+b') as f:
        if target.stat().st_size == 0:
            f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            yield
        finally:
            f.seek(0)
            if os.name == 'nt':
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(f,fcntl.LOCK_UN)
