"""Independent-UID disposable credential boundary for operator-run role processes.

Does not create users, change owners, start Docker, or install credentials.
The operator supplies an independently reviewed UID assignment. A role can
validate only its own mount; independent host/runtime inspection is required
to prove sibling mounts and privileged host access are absent.
"""
import argparse
import json
import os
import subprocess
import hmac
import socket
from pathlib import Path

from gateway import strict_json, valid_token
from approval_authority import public_fingerprint
from encrypted_state import certificate_pin
from state_backup import _safe_parent, _safe_file

ROLES = {
    "authority": {"approval.pem"},
    "worker": {"approval.der", "recipient.crt", "relay.token", "gateway.token"},
    "recovery": {"recipient.crt", "recipient.pem"},
    "evidence": {"evidence.key"},
}


def uid_plan(plan):
    if not isinstance(plan, dict) or set(plan) != set(ROLES):
        raise ValueError("exact four independent role identities required")
    if any(type(v) is not int or not 1 <= v <= 2**31-1 for v in plan.values()):
        raise ValueError("non-root numeric UID required for every role")
    if len(set(plan.values())) != len(ROLES):
        raise ValueError("independent role UIDs must differ")
    return dict(plan)


def _openssl(*args):
    p = subprocess.run(["openssl", *args], capture_output=True, timeout=10, check=False,
                       env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"})
    if p.returncode:
        raise ValueError("role key validation failed")
    return p.stdout


def verify_role(root, role, plan, *, authority_pin=None, recipient_pin=None):
    plan = uid_plan(plan)
    if role not in ROLES or os.geteuid() != plan[role]:
        raise ValueError("current UID does not match reviewed role assignment")
    root = _safe_parent(root)
    if set(os.listdir(root)) != ROLES[role]:
        raise ValueError("role mount contains missing or unexpected files")
    for name in ROLES[role]:
        path = _safe_file(root / name)
        size = path.stat().st_size
        if not 0 < size <= 8192:
            raise ValueError("role credential size outside bound")
    if role == "authority":
        public = _openssl("pkey", "-in", str(root / "approval.pem"), "-passin", "pass:", "-pubout", "-outform", "DER")
        if public_fingerprint(public) != authority_pin:
            raise ValueError("authority private key does not match independently pinned public key")
    if role == "worker":
        if public_fingerprint((root / "approval.der").read_bytes()) != authority_pin:
            raise ValueError("worker authority pin mismatch")
        tokens = [(root / name).read_text(encoding="ascii") for name in ("relay.token", "gateway.token")]
        if not all(valid_token(t) for t in tokens) or tokens[0] == tokens[1]:
            raise ValueError("independent worker tokens required")
    if role in {"worker", "recovery"}:
        if certificate_pin(root / "recipient.crt") != recipient_pin:
            raise ValueError("role recipient pin mismatch")
    if role == "recovery":
        cert_public = _openssl("x509", "-in", str(root / "recipient.crt"), "-pubkey", "-noout")
        key_public = _openssl("pkey", "-in", str(root / "recipient.pem"), "-passin", "pass:", "-pubout")
        if not hmac.compare_digest(cert_public, key_public):
            raise ValueError("recovery key does not match pinned certificate")
    if role == "evidence" and not valid_token((root / "evidence.key").read_text(encoding="ascii")):
        raise ValueError("invalid evidence key")
    return {"role": role, "uid": plan[role], "credential_files": sorted(ROLES[role]),
            "operator_mount_inspection_required": True, "production_startup_authorized": False}


def verify_container_isolation(uid):
    """Sample effective process restrictions from inside an isolated Linux role."""
    fields = {}
    with open("/proc/self/status", encoding="ascii") as f:
        for line in f:
            name, sep, value = line.partition(":")
            if sep:
                fields[name] = value.strip()
    if (os.geteuid() != uid or os.getegid() != uid or set(os.getgroups()) - {uid}
            or fields.get("NoNewPrivs") != "1"
            or any(fields.get(k) != "0000000000000000" for k in ("CapEff", "CapPrm", "CapBnd"))):
        raise ValueError("role process identity, group or capability boundary mismatch")
    mounts = {}
    with open("/proc/self/mountinfo", encoding="ascii") as f:
        for line in f:
            parts = line.split()
            if len(parts) >= 6:
                mounts[parts[4]] = parts[5].split(",")
    if any("ro" not in mounts.get(path, []) for path in ("/", "/app", "/run/bookroom-role")):
        raise ValueError("role root and source/credential mounts must be read-only")
    if {name for _, name in socket.if_nameindex()} != {"lo"}:
        raise ValueError("role process has non-loopback network interfaces")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True, choices=sorted(ROLES))
    parser.add_argument("--role-dir", required=True)
    plans = parser.add_mutually_exclusive_group(required=True)
    plans.add_argument("--uid-plan", help="reviewed JSON map of independent numeric user IDs")
    plans.add_argument("--uid-plan-json", help="non-secret reviewed UID assignment as JSON")
    parser.add_argument("--authority-pin")
    parser.add_argument("--recipient-pin")
    parser.add_argument("--confirm-disposable", action="store_true")
    parser.add_argument("--verify-container-isolation", action="store_true")
    args = parser.parse_args()
    if not args.confirm_disposable:
        raise ValueError("explicit disposable role verification required")
    if args.uid_plan_json is not None:
        raw = args.uid_plan_json.encode("utf-8")
    else:
        path = Path(args.uid_plan)
        with path.open("rb") as f:
            raw = f.read(4097)
    if len(raw) > 4096:
        raise ValueError("UID assignment exceeds size bound")
    report = verify_role(args.role_dir, args.role, strict_json(raw),
                         authority_pin=args.authority_pin, recipient_pin=args.recipient_pin)
    if args.verify_container_isolation:
        report["container_isolation_checks"] = verify_container_isolation(report["uid"])
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
