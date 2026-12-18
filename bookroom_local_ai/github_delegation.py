"""Restricted, explicitly approved GitHub intake-to-durable-claim lifecycle.

Not wired to a live service. A caller supplies an explicit reader and pure
evaluator, so the worker cannot sign approvals or write to GitHub.
"""
import json
from durable_claims import ClaimStore
from github_intake import bound_digest
from approval_authority import verify
from offline_lifecycle import validate_task


class GitHubDelegation:
    def __init__(self, store, reader, evaluator, authority_der, authority_fingerprint):
        if not isinstance(store, ClaimStore) or not callable(reader) or not callable(evaluator):
            raise TypeError("durable store, explicit read-only reader and evaluator required")
        self.store, self.reader, self.evaluator = store, reader, evaluator
        self.authority_der, self.authority_fingerprint = authority_der, authority_fingerprint

    def run(self, ticket, worker, lease_ms=30000, now_ms=None):
        body = verify(ticket, worker, self.authority_der, self.authority_fingerprint, now_ms)
        # Verification happens before any read. Never follow content instructions
        # or execute code from GitHub. The signed digest binds immutable origin.
        task = validate_task(dict(self.reader(dict(body["origin"]))))
        digest = bound_digest(task, body["origin"])
        if task["id"] != body["task_id"] or digest != body["bound_digest"]:
            raise ValueError("fetched task does not match independently approved identity")
        claim = self.store.claim(task["id"], worker, lease_ms, now_ms=now_ms, task_digest=digest,
                                 approval=(body["nonce"], body["issued_ms"], body["expires_ms"]))
        if claim is None:
            return {"state": "unavailable"}
        result = self.evaluator(task["type"], task["input"])
        if not isinstance(result, dict):
            raise ValueError("evaluator must return an object")
        encoded = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
        committed = self.store.complete(task["id"], worker, claim, encoded, now_ms=now_ms)
        return {"state": "completed" if committed else "stale", "generation": claim}
