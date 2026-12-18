"""Offline authenticated task approvals; no network, GitHub writes or executors.

HMAC authenticates one exact task digest, ID, worker, audience, validity window
and nonce. The signer is the trusted approval authority; keys must never be
shared with the relay. Callers supplying an evaluator are trusted local code.
"""
import hashlib
import hmac
import json
import re
import secrets

from offline_lifecycle import task_digest, validate_task
from durable_claims import ClaimStore

DOMAIN = b"bookroom-offline-approval-v1\x00"
AUDIENCE = "bookroom-offline-delegation-v1"
FIELDS = {"version", "audience", "task_id", "task_digest", "worker", "nonce",
          "issued_ms", "expires_ms"}
HEX = re.compile(r"[0-9a-f]{64}")


def _key(key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("independent 32-byte approval key required")
    return key


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _fields(body):
    if not isinstance(body, dict) or set(body) != FIELDS:
        raise ValueError("invalid approval shape")
    if type(body["version"]) is not int or body["version"] != 1 or body["audience"] != AUDIENCE:
        raise ValueError("invalid approval scope")
    ClaimStore._validate(body["task_id"], body["worker"])
    for name in ("nonce", "task_digest"):
        if not isinstance(body[name], str) or HEX.fullmatch(body[name]) is None:
            raise ValueError("invalid approval identity")
    issued, expires = body["issued_ms"], body["expires_ms"]
    if type(issued) is not int or type(expires) is not int:
        raise ValueError("invalid approval clock")
    ClaimStore._clock(issued)
    ClaimStore._clock(expires)
    if not 0 < expires - issued <= 300000:
        raise ValueError("invalid approval validity window")
    return body


def _mac(body, key):
    return hmac.new(_key(key), DOMAIN + _canonical(body), hashlib.sha256).hexdigest()


def issue_approval(task, worker, key, issued_ms, expires_ms, *, nonce=None):
    """Offline signer; call only after independent human approval of exact task."""
    if not isinstance(task, dict):
        raise ValueError("invalid task")
    task = validate_task(dict(task))
    body = _fields({"version": 1, "audience": AUDIENCE, "task_id": task["id"],
                    "task_digest": task_digest(task), "worker": worker,
                    "nonce": secrets.token_hex(32) if nonce is None else nonce,
                    "issued_ms": issued_ms, "expires_ms": expires_ms})
    return {"approval": body, "signature": _mac(body, key)}


def verify_approval(ticket, task, worker, key, now_ms=None):
    if not isinstance(ticket, dict) or set(ticket) != {"approval", "signature"}:
        raise ValueError("invalid signed approval")
    raw = ticket["approval"]
    if not isinstance(raw, dict):
        raise ValueError("invalid approval shape")
    body = _fields(dict(raw))
    signature = ticket["signature"]
    if (not isinstance(signature, str) or HEX.fullmatch(signature) is None
            or not hmac.compare_digest(signature, _mac(body, key))):
        raise ValueError("approval authentication failed")
    digest = task_digest(task)
    if (body["task_id"] != task["id"] or body["task_digest"] != digest
            or body["worker"] != worker):
        raise ValueError("approval does not bind requested task and worker")
    now = ClaimStore._clock(now_ms)
    if not body["issued_ms"] <= now < body["expires_ms"]:
        raise ValueError("approval outside validity window")
    return body["nonce"], body["issued_ms"], body["expires_ms"]


class ApprovedLifecycle:
    """One-use signed approval + durable claim, intentionally offline."""
    def __init__(self, store, evaluator, key):
        if not isinstance(store, ClaimStore) or not callable(evaluator):
            raise TypeError("durable claim store and explicit offline evaluator required")
        self.store, self.evaluator, self.key = store, evaluator, _key(key)

    def run(self, ticket, task, worker, lease_ms=30000, now_ms=None):
        if not isinstance(task, dict):
            raise ValueError("invalid task")
        snapshot = dict(task)
        approval = verify_approval(ticket, snapshot, worker, self.key, now_ms)
        generation = self.store.claim(snapshot["id"], worker, lease_ms, now_ms=now_ms,
                                      task_digest=task_digest(snapshot), approval=approval)
        if generation is None:
            return {"state": "unavailable"}
        result = self.evaluator(snapshot["type"], snapshot["input"])
        if not isinstance(result, dict):
            raise ValueError("evaluator must return an object")
        encoded = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
        committed = self.store.complete(snapshot["id"], worker, generation, encoded, now_ms=now_ms)
        return {"state": "completed" if committed else "stale", "generation": generation}
