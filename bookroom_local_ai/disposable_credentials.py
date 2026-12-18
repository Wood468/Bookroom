"""Explicit disposable credential provisioning. No live credential installation.

Run under an independently verified private parent. Separate role directories
are staging boundaries, not isolation against the same UID. Distribute public
material only to the worker; never share authority or recovery private keys.
"""
import argparse
import json
import os
import secrets
import subprocess
from pathlib import Path

from state_backup import _safe_parent, _safe_file
from approval_authority import public_fingerprint
from encrypted_state import certificate_pin
from role_boundary import uid_plan, ROLES


def _openssl(*args, raw=None):
    result = subprocess.run(["openssl", *args], input=raw, capture_output=True,
                            timeout=30, check=False)
    if result.returncode:
        raise ValueError("credential generation failed")
    return result.stdout


def _file(path, raw):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    _safe_file(path)


def provision(parent, *, disposable_verified, isolated_uids=None):
    if disposable_verified is not True:
        raise ValueError("independently verified disposable provisioning required")
    if isolated_uids is not None:
        isolated_uids = uid_plan(isolated_uids)
        if os.geteuid() != 0:
            raise ValueError("independent UID provisioning requires a disposable root operator")
    parent = _safe_parent(parent)
    root = parent / "bookroom-disposable-credentials"
    root.mkdir(mode=0o700)  # never overwrite existing credentials, even if incomplete
    worker, authority, recovery, evidence = (root / role for role in ("worker", "authority", "recovery", "evidence"))
    for role in (worker, authority, recovery, evidence):
        role.mkdir(mode=0o700)
        _safe_parent(role)
    for name in ("gateway.token", "relay.token"):
        _file(worker / name, secrets.token_hex(32).encode("ascii"))
    _file(evidence / "evidence.key", secrets.token_hex(32).encode("ascii"))
    signing = _openssl("genpkey", "-algorithm", "ED25519")
    _file(authority / "approval.pem", signing)
    public = _openssl("pkey", "-in", "/dev/stdin", "-pubout", "-outform", "DER", raw=signing)
    _file(worker / "approval.der", public)
    recovery_key = _openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072")
    _file(recovery / "recipient.pem", recovery_key)
    cert = _openssl("req", "-new", "-x509", "-key", "/dev/stdin", "-subj",
                    "/CN=Bookroom disposable only", "-days", "365", raw=recovery_key)
    _file(worker / "recipient.crt", cert)
    _file(recovery / "recipient.crt", cert)
    info = {"authority_sha256": public_fingerprint(public),
            "recipient_sha256": certificate_pin(worker / "recipient.crt"),
            "role_directories": ["worker", "authority", "recovery", "evidence"],
            "production_credentials": False}
    if isolated_uids is not None:
        # Only newly exclusively created files are transferred. Never repair or
        # change an existing role tree. The common parent stays operator-only.
        for role, uid in isolated_uids.items():
            directory = root / role
            if set(os.listdir(directory)) != ROLES[role]:
                raise ValueError("unexpected role staging contents")
            for name in sorted(ROLES[role]):
                path = _safe_file(directory / name)
                os.chown(path, uid, uid, follow_symlinks=False)
            os.chown(directory, uid, uid, follow_symlinks=False)
        info["isolated_uid_assignment"] = isolated_uids
    for directory in (worker, authority, recovery, evidence, root, parent):
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-parent", required=True)
    parser.add_argument("--confirm-disposable", action="store_true")
    parser.add_argument("--isolated-uids-json", help="explicit four distinct disposable UID/GID assignments; root-only")
    args = parser.parse_args()
    print(json.dumps(provision(args.private_parent, disposable_verified=args.confirm_disposable,
                               isolated_uids=json.loads(args.isolated_uids_json) if args.isolated_uids_json else None),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
