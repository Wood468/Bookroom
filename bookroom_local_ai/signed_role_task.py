"""Split-role signed synthetic task handoff; never invokes production or GitHub.

The authority emits a bounded signed ticket; the worker reads that ticket
from stdin and uses separately provisioned persistent disposable state.
Only fixed synthetic fixture text is accepted. No private key crosses roles.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from approval_authority import issue, verify
from github_intake import blob_hash, REPO, canonical, bound_digest
from gateway import strict_json, infer, valid_token
from model_config import selected_model
from github_delegation import GitHubDelegation
from role_boundary import verify_role
from restricted_worker import evaluate_synthetic, MAX_TICKET, LEASE_MS
from private_state import provision

WORKER = "disposable-worker"
TASK = {"id": "signed-role-acceptance", "type": "benchmark", "input": "Fixed synthetic role acceptance fixture only."}


def origin(commit):
    if not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("full reviewed source commit required")
    return {"repo": REPO, "commit": commit, "blob": blob_hash(canonical(TASK)),
            "path": "bookroom_tasks/" + TASK["id"] + ".json"}


def authority(root, plan, authority_pin, recipient_pin, commit, *, disposable_verified, now_ms=None):
    if disposable_verified is not True:
        raise ValueError("explicit disposable role acceptance required")
    verify_role(root, "authority", plan, authority_pin=authority_pin, recipient_pin=recipient_pin)
    now = int(time.time()*1000) if now_ms is None else now_ms
    return issue(TASK, origin(commit), WORKER, Path(root)/"approval.pem", now, now+120000)


def worker(root, plan, authority_pin, recipient_pin, commit, state_parent, raw, *, disposable_verified, now_ms=None,
           synthetic_relay=False):
    if disposable_verified is not True:
        raise ValueError("explicit disposable role acceptance required")
    verify_role(root, "worker", plan, authority_pin=authority_pin, recipient_pin=recipient_pin)
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_TICKET:
        raise ValueError("bounded signed ticket required")
    ticket = strict_json(raw)
    der = (Path(root)/"approval.der").read_bytes()
    body = verify(ticket, WORKER, der, authority_pin, now_ms)
    expected = origin(commit)
    if (body["origin"] != expected or body["task_id"] != TASK["id"]
            or body["bound_digest"] != bound_digest(TASK, expected)):
        raise ValueError("ticket is not the fixed reviewed acceptance fixture")
    state_parent = Path(state_parent)
    root = Path(root)
    if (state_parent.is_relative_to(root) or root.is_relative_to(state_parent)
            or state_parent.name != "bookroom-disposable-worker-state"):
        raise ValueError("separate explicitly named disposable state parent required")
    evaluator = evaluate_synthetic
    if synthetic_relay is True:
        # Separate explicit attestation for the fixed synthetic relay topology.
        # No arbitrary URL, GitHub access, token logging or paid fallback.
        if os.environ.get("BOOKROOM_DISPOSABLE_DAEMON_VERIFIED") != "YES" or selected_model() != "qwen3:4b":
            raise ValueError("verified synthetic Qwen3 relay required")
        token = (root / "relay.token").read_text(encoding="ascii")
        if not valid_token(token):
            raise ValueError("invalid role-specific relay token")
        def evaluator(kind, data):
            return infer(kind, data, relay_token=token)["output"]
    elif synthetic_relay is not False:
        raise ValueError("invalid synthetic relay opt-in")
    state = provision(state_parent)
    delegation = GitHubDelegation(state, lambda _: dict(TASK), evaluator, der, authority_pin)
    result = delegation.run(ticket, WORKER, lease_ms=LEASE_MS, now_ms=now_ms)
    return {"task_id": TASK["id"], "origin_commit": commit, **result,
            "production_startup_authorized": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--role", choices=["authority", "worker"], required=True)
    for name in ("role-dir", "uid-plan-json", "authority-pin", "recipient-pin", "commit"):
        p.add_argument("--"+name, required=True)
    p.add_argument("--state-parent")
    p.add_argument("--confirm-disposable", action="store_true")
    p.add_argument("--synthetic-relay", action="store_true", help="explicitly attested disposable synthetic relay only")
    a = p.parse_args()
    plan = strict_json(a.uid_plan_json)
    common = (a.role_dir, plan, a.authority_pin, a.recipient_pin, a.commit)
    if a.role == "authority":
        if a.state_parent or a.synthetic_relay:
            raise ValueError("authority must not access worker state")
        result = authority(*common, disposable_verified=a.confirm_disposable)
    else:
        if not a.state_parent:
            raise ValueError("worker state parent required")
        result = worker(*common, a.state_parent, sys.stdin.buffer.read(MAX_TICKET+1),
                        disposable_verified=a.confirm_disposable, synthetic_relay=a.synthetic_relay)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
