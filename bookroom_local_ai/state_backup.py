"""Private disposable SQLite backup and independently pinned rollback guard.

No production backups, automatic restore, encryption, or deletion. The
operator retains the latest manifest fingerprint outside the backed-up store.
A stale fingerprint cannot protect against rollback; never restore based on
an untrusted manifest or overwrite live data.
"""
import hashlib
import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

from github_intake import canonical

HEX = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"bookroom-offline-[a-z0-9-]{1,48}\.sqlite3")


def _safe_parent(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("canonical private directory required")
    st = path.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700:
        raise ValueError("owner-only backup directory required")
    return path


def _safe_file(path):
    path = Path(path)
    _safe_parent(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or stat.S_IMODE(st.st_mode) != 0o600 or st.st_nlink != 1):
            raise ValueError("private regular single-link database required")
    finally:
        os.close(fd)
    return path


def _checkpoint(db):
    """Hash consistent ordered state, including results, fences and consumed nonces."""
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")
    if db.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("SQLite foreign key integrity check failed")
    h = hashlib.sha256(b"bookroom-offline-state-v1\x00")
    counts = {}
    for table, query in (
        ("claims", "SELECT task_id,owner,generation,deadline_ms,state,result FROM claims ORDER BY task_id"),
        ("task_bindings", "SELECT task_id,digest FROM task_bindings ORDER BY task_id"),
        ("approval_nonces", "SELECT nonce,task_id,digest,owner,consumed_ms FROM approval_nonces ORDER BY nonce"),
    ):
        count = 0
        h.update(canonical([table]) + b"\n")
        for row in db.execute(query):
            h.update(canonical(row) + b"\n")
            count += 1
        counts[table] = count
    return {"state_sha256": h.hexdigest(), "counts": counts}


def _hash_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_only(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5, isolation_level=None)


def checkpoint(source):
    source = _safe_file(source)
    with closing(_read_only(source)) as db, db:
        db.execute("BEGIN")
        return _checkpoint(db)


def backup(source, destination):
    """Create exclusive SQLite online backup; return manifest and external pin.

    Run only on a disposable private store. The backup's own snapshot, not
    a separate live query, supplies the state digest and counts.
    """
    source = _safe_file(source)
    if source.name != "claims.sqlite3" or source.parent.name != "bookroom-offline-state":
        raise ValueError("provisioned disposable state required")
    destination = Path(destination)
    _safe_parent(destination.parent)
    if not NAME.fullmatch(destination.name) or destination == source:
        raise ValueError("unique disposable backup filename required")
    for suffix in ("-journal", "-wal", "-shm"):
        if os.path.lexists(str(destination) + suffix):
            raise ValueError("unexpected destination sidecar")
    fd = os.open(destination, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    os.close(fd)
    with closing(_read_only(source)) as src, closing(sqlite3.connect(destination, timeout=5)) as dst:
        deadline = time.monotonic() + 30
        def progress(*_):
            if time.monotonic() >= deadline:
                raise TimeoutError("disposable state backup deadline exceeded")
        src.backup(dst, pages=128, progress=progress, sleep=0.01)
        # Private single-process destination is normalized to rollback journal,
        # so detached verification must never depend on a separate WAL file.
        if dst.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise ValueError("backup journal normalization failed")
        state = _checkpoint(dst)
    _safe_file(destination)
    with destination.open("rb") as f:
        os.fsync(f.fileno())
    dfd = os.open(destination.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    manifest = {"version": 1, "file": destination.name, "database_sha256": _hash_file(destination), **state}
    return manifest, hashlib.sha256(canonical(manifest)).hexdigest()


def verify_backup(path, manifest, expected_manifest_sha256, expected_latest_state_sha256):
    """Reject tampering or stale state against independent latest-state pin.

    This is read-only verification, never an authorization to restore.
    """
    path = _safe_file(path)
    if not isinstance(manifest, dict) or set(manifest) != {"version", "file", "database_sha256",
                                                           "state_sha256", "counts"}:
        raise ValueError("invalid backup manifest")
    if (type(manifest["version"]) is not int or manifest["version"] != 1 or
            manifest["file"] != path.name or not NAME.fullmatch(path.name)):
        raise ValueError("invalid backup identity")
    for value in (expected_manifest_sha256, expected_latest_state_sha256,
                  manifest["database_sha256"], manifest["state_sha256"]):
        if not isinstance(value, str) or HEX.fullmatch(value) is None:
            raise ValueError("independent SHA-256 pins required")
    if hashlib.sha256(canonical(manifest)).hexdigest() != expected_manifest_sha256:
        raise ValueError("backup manifest authentication mismatch")
    if manifest["state_sha256"] != expected_latest_state_sha256:
        raise ValueError("backup state rollback rejected")
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-journal", "-wal", "-shm")):
        raise ValueError("unexpected backup sidecar")
    if _hash_file(path) != manifest["database_sha256"]:
        raise ValueError("backup bytes changed")
    if checkpoint(path) != {"state_sha256": manifest["state_sha256"], "counts": manifest["counts"]}:
        raise ValueError("backup state differs from manifest")
    return True
