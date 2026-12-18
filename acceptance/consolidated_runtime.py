"""Run both disposable synthetic acceptance phases on one dedicated empty daemon.

No Docker host provisioning, pulls, builds or production startup. The operator
must independently attest the host, daemon, image and all inputs. Cleanup
targets only full container/network IDs in verified phase reports. Unexpected
resources or failed phases stop immediately and are left for inspection.
"""
import argparse
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import role_runtime
import runtime_manifest
from disposable_runner import Runner, verify_checkout, HERE, ID, IMAGE_ID
from runtime_manifest import canonical, strict_loads, read_key

DOMAIN = b"bookroom-consolidated-disposable-v1\x00"
DEFAULT_NETWORKS = {"bridge", "host", "none"}


def _exact_ids(raw, ids):
    rows = raw.split()
    if set(rows) != ids or len(rows) != len(ids) or not all(ID.fullmatch(i) for i in rows):
        raise ValueError("daemon container inventory differs from verified phase")


def _network_names(runner, expected):
    names = runner.call("network", "ls", "--format", "{{.Name}}").split()
    if set(names) != expected or len(names) != len(expected):
        raise ValueError("daemon network inventory differs from verified phase")


def cleanup(runner, report, phase):
    """No force, prune, broad labels, or deletion of unverified resources."""
    if phase == "roles":
        ids = {r["container_id"] for r in report["role_reports"]}
        services = {r["container_id"]: r["role"] for r in report["role_reports"]}
        nets = {}
        running = set()
        if len(ids) != 4:
            raise ValueError("exact four role identities required")
    elif phase == "relay":
        ids = {r["id"] for r in report["containers"]}
        services = {r["id"]: r["service"] for r in report["containers"]}
        nets = report["networks"]
        running = {r["id"] for r in report["containers"] if r["status"] == "running"}
        if len(ids) != 3 or len(nets) != 2 or len(running) != 2:
            raise ValueError("exact relay phase identities required")
    else:
        raise ValueError("unknown cleanup phase")
    if (report["project"] != runner.project or not all(ID.fullmatch(i) for i in ids)
            or not all(ID.fullmatch(i) for i in nets.values()) or len(set(nets.values())) != len(nets)):
        raise ValueError("cleanup identities not bound to disposable project")
    runner.identity()
    _exact_ids(runner.call("ps", "-aq", "--no-trunc"), ids)
    _network_names(runner, DEFAULT_NETWORKS | set(nets))
    objects = json.loads(runner.call("inspect", *sorted(ids)))
    if not isinstance(objects, list) or len(objects) != len(ids) or {o.get("Id") for o in objects} != ids:
        raise ValueError("cleanup container inspection mismatch")
    for obj in objects:
        cid = obj["Id"]
        labels = obj.get("Config", {}).get("Labels") or {}
        prefix = "bookroom.disposable." if phase == "roles" else "com.docker.compose."
        field = "role" if phase == "roles" else "service"
        if (labels.get(prefix+"project") != runner.project or labels.get(prefix+field) != services[cid]
                or obj.get("Image") != report["image_id"]
                or obj.get("State", {}).get("Status") != ("running" if cid in running else "exited")):
            raise ValueError("cleanup object ownership, image or state mismatch")
    if nets:
        inspected = json.loads(runner.call("network", "inspect", *sorted(nets.values())))
        if (len(inspected) != len(nets) or {n.get("Name"):n.get("Id") for n in inspected} != nets
                or any(n.get("Labels", {}).get("com.docker.compose.project") != runner.project
                       or n.get("Internal") is not True
                       or set(n.get("Containers") or {}) - ids for n in inspected)):
            raise ValueError("cleanup network ownership or membership mismatch")
    runner.identity()
    if running:
        runner.call("stop", "--time", "5", *sorted(running), timeout=30)
    runner.identity()
    _exact_ids(runner.call("ps", "-aq", "--no-trunc"), ids)
    # Inspect again after stopping: never force-remove a running object.
    stopped = json.loads(runner.call("inspect", *sorted(ids)))
    if (len(stopped) != len(ids) or {c.get("Id") for c in stopped} != ids
            or any(c.get("State", {}).get("Status") != "exited" for c in stopped)):
        raise ValueError("cleanup containers did not stop")
    runner.call("rm", *sorted(ids))
    runner.identity()
    _exact_ids(runner.call("ps", "-aq", "--no-trunc"), set())
    if nets:
        _network_names(runner, DEFAULT_NETWORKS | set(nets))
        checked = json.loads(runner.call("network", "inspect", *sorted(nets.values())))
        if (len(checked) != len(nets) or {n.get("Name"):n.get("Id") for n in checked} != nets
                or any(n.get("Labels", {}).get("com.docker.compose.project") != runner.project
                       or n.get("Internal") is not True or n.get("Containers") for n in checked)):
            raise ValueError("cleanup network changed or still attached")
        runner.call("network", "rm", *sorted(nets.values()))
    runner.identity()
    _exact_ids(runner.call("ps", "-aq", "--no-trunc"), set())
    _network_names(runner, DEFAULT_NETWORKS)
    return {"phase": phase, "removed_containers": sorted(ids), "removed_networks": sorted(nets.values()),
            "empty_container_inventory": True, "default_networks_only": True}


def seal(body, key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("independent evidence key required")
    snapshot = strict_loads(canonical(body))
    return {"body": snapshot, "mac": hmac.new(key, DOMAIN + canonical(snapshot), hashlib.sha256).hexdigest()}


def verify(envelope, *, key, commit, run_id, project, digest, image_id, daemon_id, plan, authority_pin, recipient_pin):
    if not isinstance(envelope, dict) or set(envelope) != {"body", "mac"}:
        raise ValueError("invalid consolidated evidence envelope")
    body = envelope["body"]
    mac = envelope["mac"]
    if not isinstance(mac, str) or not hmac.compare_digest(mac, seal(body, key)["mac"]):
        raise ValueError("consolidated evidence authentication failed")
    fields = {"version", "daemon_id", "role_envelope", "relay_envelope", "cleanup", "production_startup_authorized",
              "independent_host_attestation_required", "real_model_benchmark_performed"}
    if (not isinstance(body, dict) or set(body) != fields or type(body["version"]) is not int or body["version"] != 1
            or not isinstance(daemon_id, str) or not 0 < len(daemon_id) <= 256
            or any(c in daemon_id for c in "\r\n") or body["daemon_id"] != daemon_id
            or body["production_startup_authorized"] is not False or body["independent_host_attestation_required"] is not True
            or body["real_model_benchmark_performed"] is not False):
        raise ValueError("invalid consolidated evidence scope")
    roles = role_runtime.verify(body["role_envelope"], key=key, commit=commit, run_id=run_id, project=project,
                                digest=digest, image_id=image_id, plan=plan, authority_pin=authority_pin, recipient_pin=recipient_pin)
    relay = runtime_manifest.verify(body["relay_envelope"], expected_commit=commit, expected_digest=digest,
                                    expected_project=project, expected_run_id=run_id, key=key)
    if relay["image_id"] != image_id:
        raise ValueError("relay image ID differs from independent pin")
    role_ids = sorted(r["container_id"] for r in roles["role_reports"])
    relay_ids = sorted(r["id"] for r in relay["containers"])
    if set(role_ids) & set(relay_ids):
        raise ValueError("phase container identities must not overlap")
    expected = [
        {"phase": "roles", "removed_containers": role_ids, "removed_networks": [],
         "empty_container_inventory": True, "default_networks_only": True},
        {"phase": "relay", "removed_containers": relay_ids, "removed_networks": sorted(relay["networks"].values()),
         "empty_container_inventory": True, "default_networks_only": True}]
    if canonical(body["cleanup"]) != canonical(expected):
        raise ValueError("cleanup evidence differs from authenticated phase identities")
    return body


def execute(runner, root, plan, authority_pin, recipient_pin, *, key, run_id, commit, image_id):
    if not IMAGE_ID.fullmatch(image_id) or runner.check() != image_id:
        raise ValueError("local image ID differs from independent pin")
    roles = role_runtime.execute(runner, root, plan, authority_pin, recipient_pin, run_id=run_id, commit=commit)
    role_envelope = role_runtime.seal(roles, key)
    role_runtime.verify(role_envelope, key=key, commit=commit, run_id=run_id, project=runner.project,
                        digest=runner.digest, image_id=image_id, plan=plan, authority_pin=authority_pin, recipient_pin=recipient_pin)
    role_cleanup = cleanup(runner, roles, "roles")
    relay = runner.run()
    relay["source_commit"] = commit
    relay_envelope = runtime_manifest.seal(relay, run_id, key)
    if relay["image_id"] != image_id:
        raise ValueError("relay image changed before cleanup")
    relay_cleanup = cleanup(runner, relay, "relay")
    body = {"version": 1, "daemon_id": runner.daemon, "role_envelope": role_envelope, "relay_envelope": relay_envelope,
            "cleanup": [role_cleanup, relay_cleanup], "production_startup_authorized": False,
            "independent_host_attestation_required": True, "real_model_benchmark_performed": False}
    envelope = seal(body, key)
    verify(envelope, key=key, commit=commit, run_id=run_id, project=runner.project, digest=runner.digest,
           image_id=image_id, daemon_id=runner.daemon, plan=plan, authority_pin=authority_pin, recipient_pin=recipient_pin)
    return envelope


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("commit","context","socket","daemon-id","project","credential-root","uid-plan-json",
                 "authority-pin","recipient-pin","run-id","evidence-key-file","image-id"):
        p.add_argument("--"+name, required=True)
    p.add_argument("--execute-synthetic", action="store_true")
    a = p.parse_args()
    verify_checkout(HERE.parent, a.commit)
    runner = Runner(a.context, a.socket, a.daemon_id, a.project, os.environ)
    plan = role_runtime.validate_plan(strict_loads(a.uid_plan_json))
    role_runtime.check_root(a.credential_root, plan, runner.source)
    roles = [role_runtime.command(r, plan, a.authority_pin, a.recipient_pin) for r in plan]
    if not runtime_manifest.HEX.fullmatch(a.run_id) or not roles:
        raise ValueError("independent run challenge required")
    key = read_key(a.evidence_key_file)
    if key.hex() == runner.env["BOOKROOM_RELAY_TOKEN"]:
        raise ValueError("independent evidence key required")
    if runner.check() != a.image_id:
        raise ValueError("local image ID differs from independent pin")
    if not a.execute_synthetic:
        print("Consolidated disposable preflight passed; no containers started")
        return
    envelope = execute(runner, a.credential_root, plan, a.authority_pin, a.recipient_pin,
                       key=key, run_id=a.run_id, commit=a.commit, image_id=a.image_id)
    verify_checkout(HERE.parent, a.commit)
    print(json.dumps(envelope, sort_keys=True))


if __name__ == "__main__":
    main()
