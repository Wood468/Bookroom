"""Authenticated encrypted disposable SQLite snapshots and candidate recovery.

OpenSSL CMS AES-256-GCM with RSA-OAEP/SHA-256 recipient wrapping. The
operator independently pins recipient certificate, ciphertext manifest and
latest logical state. No production restore, overwrite, or startup.
"""
import hashlib
import os
import re
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path

from github_intake import canonical
from state_backup import _safe_parent, _safe_file, _read_only, _checkpoint

HEX = re.compile(r"[0-9a-f]{64}")
SEALED = re.compile(r"bookroom-offline-[a-z0-9-]{1,48}\.cms")
RECOVERED = re.compile(r"bookroom-offline-recovered-[a-z0-9-]{1,40}\.sqlite3")
MAX_DB = 64 * 1024 * 1024
MAX_CIPHER = MAX_DB + 65536
ALGORITHM = "CMS-AES-256-GCM-RSA-OAEP-SHA256"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _openssl(*args, raw=None):
    result = subprocess.run(["openssl", *args], input=raw, capture_output=True,
                            timeout=30, check=False)
    if result.returncode:
        raise ValueError("authenticated CMS operation failed")
    return result.stdout


def certificate_pin(cert):
    cert = _safe_file(cert)
    return sha(_openssl("x509", "-in", str(cert), "-outform", "DER"))


def _pin(value):
    if not isinstance(value, str) or HEX.fullmatch(value) is None:
        raise ValueError("independent SHA-256 pin required")
    return value


def _recipient(cert, expected):
    if certificate_pin(cert) != _pin(expected):
        raise ValueError("recovery recipient certificate mismatch")


def _publish_new(path, raw, pattern):
    """Publish only complete bytes with private temp + atomic non-overwriting link."""
    path = Path(path)
    _safe_parent(path.parent)
    if not pattern.fullmatch(path.name) or os.path.lexists(path):
        raise ValueError("fresh disposable artifact destination required")
    for suffix in ("-journal", "-wal", "-shm"):
        if os.path.lexists(str(path) + suffix):
            raise ValueError("unexpected destination sidecar")
    fd, temp = tempfile.mkstemp(prefix=".bookroom-private-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.link(temp, path, follow_symlinks=False)  # fails if destination exists
    finally:
        os.unlink(temp)
    dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    _safe_file(path)


def _memory_snapshot(source):
    source = _safe_file(source)
    if source.name != "claims.sqlite3" or source.parent.name != "bookroom-offline-state":
        raise ValueError("provisioned disposable state required")
    with closing(_read_only(source)) as src, closing(sqlite3.connect(":memory:")) as dst:
        dst.execute("PRAGMA temp_store=MEMORY")
        page_size = src.execute("PRAGMA page_size").fetchone()[0]
        if src.execute("PRAGMA page_count").fetchone()[0] * page_size > MAX_DB:
            raise ValueError("database exceeds disposable snapshot limit")
        deadline = time.monotonic() + 30
        def progress(status, remaining, total):
            if total * page_size > MAX_DB or time.monotonic() >= deadline:
                raise ValueError("disposable snapshot resource limit exceeded")
        src.backup(dst, pages=128, progress=progress, sleep=0.01)
        # A WAL-source backup can retain WAL header bytes even in RAM.
        # VACUUM the in-memory destination so the serialized candidate is a
        # self-contained rollback-format database, never dependent on a WAL.
        dst.execute("VACUUM")
        state = _checkpoint(dst)
        raw = dst.serialize()
    if not 0 < len(raw) <= MAX_DB or raw[18:20] != b"\x01\x01":
        raise ValueError("invalid database snapshot size")
    return raw, state


def create(source, destination, cert, expected_cert_sha256):
    """SQLite consistent in-memory snapshot; publish only encrypted bytes."""
    _recipient(cert, expected_cert_sha256)
    destination = Path(destination)
    _safe_parent(destination.parent)
    if not SEALED.fullmatch(destination.name) or os.path.lexists(destination):
        raise ValueError("fresh disposable encrypted backup destination required")
    raw, state = _memory_snapshot(source)
    encrypted = _openssl("cms", "-encrypt", "-aes-256-gcm", "-binary", "-outform", "DER",
                         "-recip", str(cert), "-keyopt", "rsa_padding_mode:oaep",
                         "-keyopt", "rsa_oaep_md:sha256", "-keyopt", "rsa_mgf1_md:sha256", raw=raw)
    if not 0 < len(encrypted) <= MAX_CIPHER:
        raise ValueError("invalid encrypted snapshot size")
    manifest = {"version": 1, "algorithm": ALGORITHM, "file": destination.name,
                "recipient_sha256": expected_cert_sha256, "ciphertext_sha256": sha(encrypted),
                "database_sha256": sha(raw), **state}
    _publish_new(destination, encrypted, SEALED)
    return manifest, sha(canonical(manifest))


def recover(path, manifest, *, expected_manifest_sha256, expected_latest_state_sha256,
            cert, expected_cert_sha256, recovery_key, destination):
    """Authenticate and decrypt into a NEW disposable candidate, never live state."""
    path = _safe_file(path)
    _recipient(cert, expected_cert_sha256)
    recovery_key = _safe_file(recovery_key)
    destination = Path(destination)
    _safe_parent(destination.parent)
    if not RECOVERED.fullmatch(destination.name) or os.path.lexists(destination):
        raise ValueError("fresh disposable recovery candidate required")
    fields = {"version", "algorithm", "file", "recipient_sha256", "ciphertext_sha256",
              "database_sha256", "state_sha256", "counts"}
    if (not isinstance(manifest, dict) or set(manifest) != fields
            or type(manifest["version"]) is not int or manifest["version"] != 1
            or manifest["algorithm"] != ALGORITHM or manifest["file"] != path.name
            or not SEALED.fullmatch(path.name)):
        raise ValueError("invalid encrypted backup manifest")
    if (sha(canonical(manifest)) != _pin(expected_manifest_sha256)
            or manifest["recipient_sha256"] != expected_cert_sha256):
        raise ValueError("encrypted backup manifest or recipient mismatch")
    if manifest["state_sha256"] != _pin(expected_latest_state_sha256):
        raise ValueError("encrypted backup rollback rejected")
    for name in ("ciphertext_sha256", "database_sha256"):
        _pin(manifest[name])
    with path.open("rb") as source:
        encrypted = source.read(MAX_CIPHER + 1)
    if len(encrypted) > MAX_CIPHER or sha(encrypted) != manifest["ciphertext_sha256"]:
        raise ValueError("encrypted backup bytes changed")
    # OpenSSL validates the GCM authentication tag before a successful return.
    raw = _openssl("cms", "-decrypt", "-binary", "-inform", "DER", "-recip", str(cert),
                   "-inkey", str(recovery_key), "-passin", "pass:", raw=encrypted)
    if not 0 < len(raw) <= MAX_DB or sha(raw) != manifest["database_sha256"]:
        raise ValueError("decrypted database bytes mismatch")
    with closing(sqlite3.connect(":memory:")) as db:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        if _checkpoint(db) != {"state_sha256": manifest["state_sha256"], "counts": manifest["counts"]}:
            raise ValueError("recovered logical state mismatch")
    _publish_new(destination, raw, RECOVERED)
    return {"candidate": destination.name, "state_sha256": manifest["state_sha256"],
            "counts": manifest["counts"], "production_restore_authorized": False}
