"""Independent-UID disposable credential boundary for operator-run role processes.

Does not create users, change owners, start Docker, or install credentials.
The operator supplies an independently reviewed UID assignment. A role can
validate only its own mount; independent host/runtime inspection is required
to prove sibling mounts and privileged host access are absent.
"""
import argparse
import json
import os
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
    if role == "worker":
        if public_fingerprint((root / "approval.der").read_bytes()) != authority_pin:
            raise ValueError("worker authority pin mismatch")
        tokens = [(root / name).read_text(encoding="ascii") for name in ("relay.token", "gateway.token")]
        if not all(valid_token(t) for t in tokens) or tokens[0] == tokens[1]:
            raise ValueError("independent worker tokens required")
    if role in {"worker", "recovery"}:
        if certificate_pin(root / "recipient.crt") != recipient_pin:
            raise ValueError("role recipient pin mismatch")
    if role == "evidence" and not valid_token((root / "evidence.key").read_text(encoding="ascii")):
        raise ValueError("invalid evidence key")
    return {"role": role, "uid": plan[role], "credential_files": sorted(ROLES[role]),
            "operator_mount_inspection_required": True, "production_startup_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", required=True, choices=sorted(ROLES))
    parser.add_argument("--role-dir", required=True)
    parser.add_argument("--uid-plan", required=True, help="reviewed JSON map of independent numeric user IDs")
    parser.add_argument("--authority-pin")
    parser.add_argument("--recipient-pin")
    parser.add_argument("--confirm-disposable", action="store_true")
    args = parser.parse_args()
    if not args.confirm_disposable:
        raise ValueError("explicit disposable role verification required")
    path = Path(args.uid_plan)
    with path.open("rb") as f:
        raw = f.read(4097)
    if len(raw) > 4096:
        raise ValueError("UID assignment exceeds size bound")
    print(json.dumps(verify_role(args.role_dir, args.role, strict_json(raw),
                                 authority_pin=args.authority_pin, recipient_pin=args.recipient_pin),
                     sort_keys=True))


if __name__ == "__main__":
    main()
