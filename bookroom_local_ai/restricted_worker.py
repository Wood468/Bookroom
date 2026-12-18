"""One-shot fixture-only worker executable; no live GitHub/Ollama startup.

The authority has already signed an exact immutable task. The worker receives
only public verification material, a private ticket file and reviewed fixture.
Never use production inputs or state paths. No poller, shell or network.
"""
import argparse
import base64
import json
import subprocess
import sys
from pathlib import Path

from gateway import strict_json, validate_output
from approval_authority import verify
from github_delegation import GitHubDelegation
from github_intake import decode_contents, MAX_RAW, blob_hash
from private_state import provision
from state_backup import _safe_file

MAX_TICKET = 16384
LEASE_MS = 60000
WORKER_TIMEOUT = 10


def _read(path, limit):
    path = _safe_file(path)
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("invalid worker input size")
    return raw


def evaluate_synthetic(kind, data):
    # Separate bounded process, fixed module and isolated Python execution.
    # Do not inherit credentials or environment overrides.
    script = Path(__file__).resolve().with_name("synthetic_worker.py")
    response = subprocess.run([sys.executable, "-I", str(script)],
                              input=json.dumps({"kind": kind, "data": data}).encode("utf-8"),
                              capture_output=True, timeout=WORKER_TIMEOUT,
                              env={"LANG": "C.UTF-8"}, check=False)
    if response.returncode or len(response.stdout) > 65536:
        raise ValueError("synthetic worker failed")
    return validate_output(kind, strict_json(response.stdout))


def run_once(*, ticket_file, fixture_file, authority_der_file, authority_fingerprint,
             private_state_parent, worker, disposable_verified, now_ms=None):
    if disposable_verified is not True:
        raise ValueError("explicit disposable fixture worker attestation required")
    ticket = strict_json(_read(ticket_file, MAX_TICKET))
    der = _read(authority_der_file, 44)
    # Fail closed before provisioning state for an untrusted request.
    verify(ticket, worker, der, authority_fingerprint, now_ms)
    # File reader is fixed and in-memory; no URL or live GitHub credentials.
    raw = _read(fixture_file, MAX_RAW)
    store = provision(private_state_parent)
    def reader(origin):
        return decode_contents({"type": "file", "encoding": "base64", "path": origin["path"],
                                "sha": blob_hash(raw), "size": len(raw),
                                "content": base64.b64encode(raw).decode("ascii")}, origin)
    runner = GitHubDelegation(store, reader, evaluate_synthetic, der, authority_fingerprint)
    result = runner.run(ticket, worker, lease_ms=LEASE_MS, now_ms=now_ms)
    return {"evidence_kind": "synthetic_fixture", **result, "production_startup_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticket-file", required=True)
    parser.add_argument("--fixture-file", required=True)
    parser.add_argument("--authority-der-file", required=True)
    parser.add_argument("--authority-fingerprint", required=True)
    parser.add_argument("--private-state-parent", required=True)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--confirm-disposable", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run_once(ticket_file=args.ticket_file, fixture_file=args.fixture_file,
                              authority_der_file=args.authority_der_file,
                              authority_fingerprint=args.authority_fingerprint,
                              private_state_parent=args.private_state_parent, worker=args.worker,
                              disposable_verified=args.confirm_disposable), sort_keys=True))


if __name__ == "__main__":
    main()
