"""Offline, explicit reconciliation of downloaded public Git blobs.

No network, Docker, GitHub writes, or production access. The public files must
be independently obtained and their expected Git blob SHAs supplied by operator.
"""
import argparse
import hashlib
import os
import tempfile
from pathlib import Path


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def reconcile(local: Path, public: Path, expected_sha: str, *, apply: bool = False) -> dict:
    if not (len(expected_sha) == 40 and all(c in '0123456789abcdef' for c in expected_sha)):
        raise ValueError('expected full public Git blob SHA')
    if local.is_symlink() or public.is_symlink() or not local.is_file() or not public.is_file():
        raise ValueError('both inputs must be existing regular, non-symlink files')
    local_bytes, public_bytes = local.read_bytes(), public.read_bytes()
    actual = git_blob_sha(public_bytes)
    if actual != expected_sha:
        raise ValueError('downloaded public source does not match expected Git blob')
    before = git_blob_sha(local_bytes)
    if before == expected_sha or not apply:
        return {'local_before': before, 'public': actual, 'matched': before == actual, 'applied': False}
    backup = local.with_name(local.name + '.' + before[:12] + '.backup')
    with backup.open('xb') as f:
        f.write(local_bytes)
        f.flush()
        os.fsync(f.fileno())
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=local.parent, prefix='.reconcile-', delete=False) as f:
            temp_name = f.name
            f.write(public_bytes)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp_name, local.stat().st_mode & 0o777)
        os.replace(temp_name, local)
        temp_name = None
        if git_blob_sha(local.read_bytes()) != expected_sha:
            raise RuntimeError('post-write Git blob mismatch; restore backup manually')
    finally:
        if temp_name is not None:
            os.unlink(temp_name)
    return {'local_before': before, 'public': actual, 'matched': True,
            'applied': True, 'backup': str(backup)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('local', type=Path)
    p.add_argument('public', type=Path)
    p.add_argument('expected_blob_sha')
    p.add_argument('--apply', action='store_true', help='back up local file then atomically replace')
    a = p.parse_args()
    print(reconcile(a.local, a.public, a.expected_blob_sha, apply=a.apply))


if __name__ == '__main__':
    main()
