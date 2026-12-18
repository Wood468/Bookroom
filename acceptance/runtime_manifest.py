"""Commit-bound HMAC envelopes for redacted disposable runtime evidence.

Authentication proves integrity relative to an independently held operator key;
it does not prove that a daemon or an image was independently trusted. No
network calls, Docker operations, key generation or production access.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import stat
from pathlib import Path

DOMAIN = b"bookroom-disposable-evidence-v1\x00"
HEX = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
PROJECT = re.compile(r"bookroom-acceptance-[a-z0-9-]{1,40}")
MARKERS = [
    "Synthetic authenticated relay acceptance passed",
    "Disposable active egress and DNS probes passed; additional daemon evidence required",
]


def read_key(path):
    """Read an existing independently provisioned 0600 key; never generate it."""
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("canonical absolute evidence key path required")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or stat.S_IMODE(st.st_mode) != 0o600 or st.st_nlink != 1 or st.st_size != 64):
            raise ValueError("independent owner-only hexadecimal evidence key required")
        raw = os.read(fd, 65)
    finally:
        os.close(fd)
    try:
        value = raw.decode("ascii")
    except UnicodeError:
        raise ValueError("invalid evidence key encoding") from None
    if HEX.fullmatch(value) is None:
        raise ValueError("invalid evidence key")
    return bytes.fromhex(value)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("ascii")


def strict_loads(raw):
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError("duplicate evidence key")
            result[k] = v
        return result
    def reject(_):
        raise ValueError("nonfinite evidence value")
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)


def _hex(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def _validate(evidence):
    expected = {"source_commit", "project", "publisher_digest", "image_id", "containers",
                "networks", "probe_markers", "limitations"}
    if not isinstance(evidence, dict) or set(evidence) != expected:
        raise ValueError("unexpected redacted evidence fields")
    if (not isinstance(evidence["source_commit"], str) or not COMMIT.fullmatch(evidence["source_commit"])
            or not isinstance(evidence["project"], str) or not PROJECT.fullmatch(evidence["project"])
            or not _hex(evidence["publisher_digest"])
            or not isinstance(evidence["image_id"], str)
            or not evidence["image_id"].startswith("sha256:") or not _hex(evidence["image_id"][7:])):
        raise ValueError("invalid source or image identity")
    project = evidence["project"]
    nets = evidence["networks"]
    names = {project + "_worker_net", project + "_upstream_net"}
    if (not isinstance(nets, dict) or set(nets) != names or not all(_hex(v) for v in nets.values())
            or len(set(nets.values())) != 2):
        raise ValueError("invalid evidence network identity")
    containers = evidence["containers"]
    expected_nets = {"relay": names, "ollama": {project + "_upstream_net"},
                     "probe": {project + "_worker_net"}}
    if not isinstance(containers, list) or len(containers) != 3:
        raise ValueError("invalid evidence containers")
    seen, ids = set(), set()
    for c in containers:
        if not isinstance(c, dict) or set(c) != {"service", "id", "image_id", "networks", "status"}:
            raise ValueError("unexpected container fields")
        service = c["service"]
        if (not isinstance(service, str) or service not in expected_nets or service in seen
                or not _hex(c["id"]) or c["id"] in ids or c["image_id"] != evidence["image_id"]
                or c["networks"] != sorted(expected_nets[service])
                or c["status"] != ("exited" if service == "probe" else "running")):
            raise ValueError("invalid container evidence topology")
        seen.add(service)
        ids.add(c["id"])
    if evidence["probe_markers"] != MARKERS or evidence["limitations"] != (
            "Operator daemon and image attestation still required; sampled probes do not prove absolute isolation"):
        raise ValueError("probe markers or limitations missing")
    return evidence


def _mac(body, key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("independent 32-byte evidence key required")
    return hmac.new(key, DOMAIN + canonical(body), hashlib.sha256).hexdigest()


def seal(evidence, run_id, key):
    if not _hex(run_id):
        raise ValueError("independent 32-byte run challenge required")
    # Snapshot and validate the exact signed bytes, not mutable caller data.
    evidence = _validate(strict_loads(canonical(evidence)))
    body = {"version": 1, "run_id": run_id, "evidence": evidence}
    return {"body": body, "signature": _mac(body, key)}


def verify(envelope, *, expected_commit, expected_digest, expected_project, expected_run_id, key):
    if not isinstance(envelope, dict) or set(envelope) != {"body", "signature"}:
        raise ValueError("invalid evidence envelope")
    body = strict_loads(canonical(envelope["body"]))
    signature = envelope["signature"]
    if (not isinstance(body, dict) or set(body) != {"version", "run_id", "evidence"}
            or type(body["version"]) is not int or body["version"] != 1
            or not _hex(body["run_id"]) or not _hex(signature)
            or not hmac.compare_digest(signature, _mac(body, key))):
        raise ValueError("evidence authentication failed")
    evidence = _validate(body["evidence"])
    if (body["run_id"] != expected_run_id or evidence["source_commit"] != expected_commit
            or evidence["publisher_digest"] != expected_digest or evidence["project"] != expected_project):
        raise ValueError("evidence does not bind expected run, commit, digest and project")
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--key-file", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    with open(args.manifest, "rb") as f:
        raw = f.read(65537)
    if len(raw) > 65536:
        raise ValueError("evidence envelope too large")
    verify(strict_loads(raw), expected_commit=args.commit, expected_digest=args.digest,
           expected_project=args.project, expected_run_id=args.run_id, key=read_key(args.key_file))
    print("Authenticated commit-bound synthetic evidence; independent runtime trust still required")


if __name__ == "__main__":
    main()
