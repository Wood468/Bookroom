"""Offline Ed25519 approval authority / public-key worker verification.

Requires a trusted local OpenSSL installation with Ed25519 support. Private
signing material stays with the offline authority; worker only receives a
pinned DER public key. No automatic approval issuance or remote execution.
"""
import hashlib
import hmac
import os
import re
import secrets
import stat
import subprocess
import tempfile
from pathlib import Path

from durable_claims import ClaimStore
from github_intake import canonical, validate_origin, bound_digest, TASK_ID, HEX64
from offline_lifecycle import validate_task

DOMAIN = b"bookroom-github-approval-v2\x00"
AUDIENCE = "bookroom-github-readonly-v2"
DER_PREFIX = bytes.fromhex("302a300506032b6570032100")
FIELDS = {"version", "audience", "authority", "origin", "task_id", "bound_digest",
          "worker", "nonce", "issued_ms", "expires_ms"}


def _openssl(*args, stdin=None):
    result = subprocess.run(["openssl", *args], input=stdin, capture_output=True, timeout=10, check=False)
    if result.returncode:
        raise ValueError("Ed25519 operation failed")
    return result.stdout


def public_fingerprint(der):
    if type(der) is not bytes or len(der) != 44 or not der.startswith(DER_PREFIX):
        raise ValueError("Ed25519 public key DER required")
    return hashlib.sha256(der).hexdigest()


def _private_key(path):
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("canonical offline signing key path required")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or stat.S_IMODE(st.st_mode) != 0o600 or st.st_nlink != 1
                or not 0 < st.st_size <= 4096):
            raise ValueError("private signing key must be owner-only and single-link")
        raw = os.read(fd, 4097)
        if len(raw) != st.st_size:
            raise ValueError("signing key changed while reading")
        return raw
    finally:
        os.close(fd)


def _fields(body):
    if not isinstance(body, dict) or set(body) != FIELDS:
        raise ValueError("invalid GitHub approval shape")
    if type(body["version"]) is not int or body["version"] != 2 or body["audience"] != AUDIENCE:
        raise ValueError("invalid approval scope")
    ClaimStore._validate(body["task_id"], body["worker"])
    if not TASK_ID.fullmatch(body["task_id"]):
        raise ValueError("invalid GitHub task ID")
    body = dict(body)
    body["origin"] = validate_origin(body["origin"])
    if body["origin"]["path"] != "bookroom_tasks/" + body["task_id"] + ".json":
        raise ValueError("approval path and task mismatch")
    for name in ("authority", "bound_digest", "nonce"):
        if not isinstance(body[name], str) or HEX64.fullmatch(body[name]) is None:
            raise ValueError("invalid approval identity")
    issued, expires = body["issued_ms"], body["expires_ms"]
    if type(issued) is not int or type(expires) is not int:
        raise ValueError("invalid approval clock")
    ClaimStore._clock(issued)
    ClaimStore._clock(expires)
    if not 0 < expires - issued <= 300000:
        raise ValueError("invalid approval window")
    return body


def _write_private(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(raw)


def issue(task, origin, worker, private_key_path, issued_ms, expires_ms, *, nonce=None):
    """Operator-only signing after reviewing the exact immutable task."""
    task = validate_task(dict(task))
    origin = validate_origin(origin)
    with tempfile.TemporaryDirectory(prefix="bookroom-authority-") as tmp:
        root = Path(tmp)
        private = _private_key(private_key_path)
        # Pass private material by pipe instead of creating another key file.
        der = _openssl("pkey", "-in", "/dev/stdin", "-passin", "pass:", "-pubout", "-outform", "DER", stdin=private)
        body = _fields({"version": 2, "audience": AUDIENCE, "authority": public_fingerprint(der),
                        "origin": origin, "task_id": task["id"], "bound_digest": bound_digest(task, origin),
                        "worker": worker, "nonce": secrets.token_hex(32) if nonce is None else nonce,
                        "issued_ms": issued_ms, "expires_ms": expires_ms})
        message = root / "message"
        _write_private(message, DOMAIN + canonical(body))
        signature = _openssl("pkeyutl", "-sign", "-rawin", "-inkey", "/dev/stdin",
                             "-passin", "pass:", "-in", str(message), stdin=private)
        if len(signature) != 64:
            raise ValueError("invalid Ed25519 signature length")
        return {"approval": body, "signature": signature.hex()}


def verify(ticket, worker, public_der, expected_fingerprint, now_ms=None):
    """Public-key-only verification; never accesses signing key or GitHub."""
    if (not isinstance(expected_fingerprint, str) or HEX64.fullmatch(expected_fingerprint) is None
            or not hmac.compare_digest(public_fingerprint(public_der), expected_fingerprint)):
        raise ValueError("untrusted approval authority")
    if not isinstance(ticket, dict) or set(ticket) != {"approval", "signature"}:
        raise ValueError("invalid signed GitHub approval")
    body = _fields(ticket["approval"])
    sig = ticket["signature"]
    if (body["authority"] != expected_fingerprint or body["worker"] != worker
            or not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig)):
        raise ValueError("approval authority or worker mismatch")
    now = ClaimStore._clock(now_ms)
    if not body["issued_ms"] <= now < body["expires_ms"]:
        raise ValueError("approval outside validity window")
    with tempfile.TemporaryDirectory(prefix="bookroom-verifier-") as tmp:
        root = Path(tmp)
        public, message, signature = root / "authority.der", root / "message", root / "signature"
        _write_private(public, public_der)
        _write_private(message, DOMAIN + canonical(body))
        _write_private(signature, bytes.fromhex(sig))
        _openssl("pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                 "-inkey", str(public), "-in", str(message), "-sigfile", str(signature))
    return body
