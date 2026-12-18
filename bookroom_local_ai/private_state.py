"""POSIX private state provisioning for disposable offline lifecycle only.

The operator supplies an existing private parent they control; never pass a
production path. This protects against other local UIDs, not a compromised
same-UID process or privileged host. No permission repair or deletion.
"""
import os
import stat
from pathlib import Path

from durable_claims import ClaimStore

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE_FLAGS = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC
STATE_NAME = "bookroom-offline-state"
DB_NAME = "claims.sqlite3"


def _private(st, kind, mode):
    if (not kind(st.st_mode) or st.st_uid != os.geteuid()
            or stat.S_IMODE(st.st_mode) != mode):
        raise ValueError("state must have expected type, owner and exact private mode")


def _check_file(fd):
    st = os.fstat(fd)
    _private(st, stat.S_ISREG, 0o600)
    if st.st_nlink != 1:
        raise ValueError("state file must not have additional hard links")


def provision(parent):
    """Open/create one state directory and DB without overwriting existing bytes."""
    parent = Path(parent)
    if not parent.is_absolute() or parent.resolve(strict=True) != parent:
        raise ValueError("absolute canonical private parent required")
    pfd = os.open(parent, DIR_FLAGS)
    try:
        _private(os.fstat(pfd), stat.S_ISDIR, 0o700)
        try:
            os.mkdir(STATE_NAME, mode=0o700, dir_fd=pfd)
        except FileExistsError:
            pass
        dfd = os.open(STATE_NAME, DIR_FLAGS, dir_fd=pfd)
        try:
            _private(os.fstat(dfd), stat.S_ISDIR, 0o700)
            # Refuse unknown files or unsafe DB sidecars before SQLite opens.
            allowed = {DB_NAME, DB_NAME + "-journal", DB_NAME + "-wal", DB_NAME + "-shm"}
            names = set(os.listdir(dfd))
            if names and DB_NAME not in names:
                raise ValueError("database sidecar exists without database")
            for name in names:
                if name not in allowed:
                    raise ValueError("unexpected file in private state directory")
                fd = os.open(name, FILE_FLAGS | os.O_NONBLOCK, dir_fd=dfd)
                try:
                    _check_file(fd)
                finally:
                    os.close(fd)
            try:
                fd = os.open(DB_NAME, FILE_FLAGS | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=dfd)
            except FileExistsError:
                fd = os.open(DB_NAME, FILE_FLAGS | os.O_NONBLOCK, dir_fd=dfd)
            try:
                _check_file(fd)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(dfd)
        finally:
            os.close(dfd)
        os.fsync(pfd)
    finally:
        os.close(pfd)
    # SQLite needs its normal pathname for journal handling. The containing
    # directory is private and the operator owns its canonical ancestor tree.
    return ClaimStore(parent / STATE_NAME / DB_NAME)
