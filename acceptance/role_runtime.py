"""Executable independent-role Docker probes; synthetic credentials only.

Run only on a separately verified, empty disposable daemon. No pulls, build,
production startup, automatic deletion, or transfer of private credentials to
the runner. Each container receives exactly its own role directory read-only.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import stat
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from disposable_runner import Runner, verify_checkout, single, parse_env, ID, HERE
from runtime_manifest import HEX, canonical, read_key, strict_loads

ROLES = {"authority": ["approval.pem"], "worker": ["approval.der", "gateway.token", "recipient.crt", "relay.token"],
         "recovery": ["recipient.crt", "recipient.pem"], "evidence": ["evidence.key"]}
DOMAIN = b"bookroom-disposable-role-runtime-v1\x00"


def validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) != set(ROLES):
        raise ValueError("four role UIDs required")
    if any(type(uid) is not int or not 0 < uid < 2**31 for uid in plan.values()) or len(set(plan.values())) != 4:
        raise ValueError("four distinct non-root role UIDs required")
    return dict(plan)


def check_root(root, plan, source):
    root = Path(root)
    if any(c in str(root) + str(source) for c in ",\r\n"):
        raise ValueError("ambiguous Docker mount path")
    if (not root.is_absolute() or root.resolve(strict=True) != root
            or root.name != "bookroom-disposable-credentials"
            or root.is_relative_to(source.parent) or source.is_relative_to(root)):
        raise ValueError("canonical disposable credentials outside checkout required")
    st = root.stat()
    if not stat.S_ISDIR(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o700 or st.st_uid != os.geteuid():
        raise ValueError("operator-owned private credential parent required")
    if set(os.listdir(root)) != set(plan):
        raise ValueError("unexpected role directories")
    for role, uid in plan.items():
        path = root / role
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o700 or st.st_uid != uid or st.st_gid != uid:
            raise ValueError("role directory must have reviewed distinct UID/GID")
    return root


def command(role, plan, authority_pin, recipient_pin):
    if role not in ROLES or not HEX.fullmatch(authority_pin) or not HEX.fullmatch(recipient_pin):
        raise ValueError("role and independently recorded public pins required")
    return ["python", "-B", "/app/role_boundary.py", "--confirm-disposable", "--verify-container-isolation",
            "--role", role, "--role-dir", "/run/bookroom-role",
            "--uid-plan-json", json.dumps(plan, sort_keys=True, separators=(",", ":")),
            "--authority-pin", authority_pin, "--recipient-pin", recipient_pin]


def inspect_role(container, *, role, uid, project, image, digest, image_env, source, directory, cmd, status):
    config, host, state = container["Config"], container["HostConfig"], container["State"]
    cid = container.get("Id")
    if not ID.fullmatch(str(cid)) or container.get("Image") != image or config.get("Image") != "python@sha256:" + digest:
        raise ValueError("role image or container identity mismatch")
    if (config.get("User") != f"{uid}:{uid}" or config.get("Cmd") != cmd or config.get("Entrypoint")
            or config.get("WorkingDir") != "/app" or parse_env(config.get("Env")) != image_env
            or (config.get("Labels") or {}).get("bookroom.disposable.role") != role
            or (config.get("Labels") or {}).get("bookroom.disposable.project") != project):
        raise ValueError("role identity, command or environment mismatch")
    if (host.get("NetworkMode") != "none" or host.get("Privileged") is not False
            or host.get("ReadonlyRootfs") is not True or host.get("CapDrop") != ["ALL"] or host.get("CapAdd")
            or host.get("SecurityOpt") != ["no-new-privileges:true"] or host.get("Memory") != 134217728
            or host.get("PidsLimit") != 64 or host.get("PortBindings") or host.get("PublishAllPorts")
            or host.get("Devices") or host.get("DeviceRequests") or host.get("VolumesFrom")
            or host.get("PidMode") or host.get("IpcMode") == "host" or host.get("AutoRemove")
            or host.get("RestartPolicy", {}).get("Name", "no") not in ("", "no")):
        raise ValueError("role isolation or resource policy mismatch")
    mounts = container.get("Mounts", [])
    expected = {"/app": str(source), "/run/bookroom-role": str(directory)}
    if len(mounts) != 2:
        raise ValueError("unexpected role mounts")
    for m in mounts:
        if (m.get("Type") != "bind" or m.get("RW") is not False
                or expected.pop(m.get("Destination"), None) != m.get("Source")):
            raise ValueError("role bind source mismatch")
    if expected or any((container.get("NetworkSettings", {}).get("Ports") or {}).values()):
        raise ValueError("role ports or mounts mismatch")
    nets = container.get("NetworkSettings", {}).get("Networks") or {}
    if set(nets) - {"none"}:
        raise ValueError("unexpected role network endpoint")
    if state.get("Status") != status or (status == "exited" and state.get("ExitCode") != 0):
        raise ValueError("role did not reach expected state")
    return cid


def probe_report(raw, role, uid):
    if len(raw) > 8192:
        raise ValueError("role report exceeds bound")
    report = strict_loads(raw)
    expected = {"role": role, "uid": uid, "credential_files": ROLES[role],
                "operator_mount_inspection_required": True, "production_startup_authorized": False,
                "container_isolation_checks": True}
    if canonical(report) != canonical(expected):
        raise ValueError("unexpected or unredacted role probe report")
    return report


def execute(runner, credential_root, plan, authority_pin, recipient_pin, *, run_id, commit, root_check=check_root):
    plan = validate_plan(plan)
    if not HEX.fullmatch(run_id) or not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("independent run and source identity required")
    commands = {role: command(role, plan, authority_pin, recipient_pin) for role in ROLES}
    root = root_check(credential_root, plan, runner.source)
    image = runner.check()
    ids, reports = set(), []
    for role, uid in sorted(plan.items()):
        runner.identity()
        directory = root / role
        cmd = commands[role]
        # --mount fails rather than silently creating a missing bind source.
        cid = runner.call("create", "--pull", "never", "--network", "none", "--read-only",
                          "--user", f"{uid}:{uid}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                          "--pids-limit", "64", "--memory", "128m", "--restart", "no",
                          "--label", "bookroom.disposable.role=" + role,
                          "--label", "bookroom.disposable.project=" + runner.project,
                          "--mount", f"type=bind,src={runner.source},dst=/app,readonly",
                          "--mount", f"type=bind,src={directory},dst=/run/bookroom-role,readonly",
                          "--workdir", "/app", runner.image, *cmd).strip()
        if not ID.fullmatch(cid) or cid in ids:
            raise ValueError("unexpected role container identity")
        ids.add(cid)
        kwargs = dict(role=role, uid=uid, project=runner.project, image=image, digest=runner.digest,
                      image_env=runner.image_env, source=runner.source, directory=directory, cmd=cmd)
        created = single(json.loads(runner.call("inspect", cid)))
        if inspect_role(created, status="created", **kwargs) != cid:
            raise ValueError("role pre-start identity mismatch")
        runner.identity()
        runner.call("start", cid)
        if runner.call("wait", cid, timeout=60).strip() != "0":
            raise ValueError("role process failed")
        exited = single(json.loads(runner.call("inspect", cid)))
        if inspect_role(exited, status="exited", **kwargs) != cid:
            raise ValueError("role post-run identity mismatch")
        report = probe_report(runner.call("logs", cid), role, uid)
        reports.append({"container_id": cid, **report})
    runner.identity()
    actual = runner.call("ps", "-aq", "--no-trunc").split()
    if set(actual) != ids or len(actual) != len(ids):
        raise ValueError("unexpected daemon containers after role probes")
    return {"source_commit": commit, "run_id": run_id, "project": runner.project,
            "digest": runner.digest, "image_id": image, "role_reports": reports,
            "authority_pin": authority_pin, "recipient_pin": recipient_pin,
            "production_startup_authorized": False, "independent_host_attestation_required": True}


def seal(report, key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("independent evidence key required")
    return {"report": report, "mac": hmac.new(key, DOMAIN + canonical(report), hashlib.sha256).hexdigest()}


def verify(envelope, *, key, commit, run_id, project, digest, image_id, plan, authority_pin, recipient_pin):
    if not isinstance(envelope, dict) or set(envelope) != {"report", "mac"}:
        raise ValueError("invalid role evidence envelope")
    if (not re.fullmatch(r"[a-f0-9]{40}", commit) or not all(HEX.fullmatch(v) for v in (run_id, digest, authority_pin, recipient_pin))
            or not re.fullmatch(r"bookroom-acceptance-[a-z0-9-]{1,40}", project)
            or not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id)):
        raise ValueError("independently pinned evidence identities required")
    report = envelope["report"]
    mac = envelope["mac"]
    if not isinstance(mac, str) or not HEX.fullmatch(mac) or not hmac.compare_digest(mac, seal(report, key)["mac"]):
        raise ValueError("role evidence authentication failed")
    fields = {"source_commit", "run_id", "project", "digest", "image_id", "role_reports",
              "authority_pin", "recipient_pin", "production_startup_authorized", "independent_host_attestation_required"}
    if (not isinstance(report, dict) or set(report) != fields or report["source_commit"] != commit
            or report["run_id"] != run_id or report["project"] != project or report["digest"] != digest
            or report["authority_pin"] != authority_pin or report["recipient_pin"] != recipient_pin
            or report["production_startup_authorized"] is not False
            or report["independent_host_attestation_required"] is not True
            or report["image_id"] != image_id):
        raise ValueError("role evidence differs from independently expected run")
    plan = validate_plan(plan)
    rows = report["role_reports"]
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("exact four role reports required")
    seen, ids = set(), set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid role report")
        row = dict(row)
        cid = row.pop("container_id", None)
        role = row.get("role")
        if role not in plan or role in seen or not ID.fullmatch(str(cid)) or cid in ids:
            raise ValueError("role/container identity mismatch")
        probe_report(canonical(row), role, plan[role])
        seen.add(role)
        ids.add(cid)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for option in ("commit", "context", "socket", "daemon-id", "project", "credential-root", "uid-plan-json",
                   "authority-pin", "recipient-pin", "run-id", "evidence-key-file"):
        p.add_argument("--" + option, required=True)
    p.add_argument("--execute-synthetic", action="store_true")
    a = p.parse_args()
    verify_checkout(HERE.parent, a.commit)
    runner = Runner(a.context, a.socket, a.daemon_id, a.project, os.environ)
    plan = validate_plan(strict_loads(a.uid_plan_json))
    if not a.execute_synthetic:
        check_root(a.credential_root, plan, runner.source)
        runner.check()
        print("Role runtime preflight passed; no containers started")
        return
    key = read_key(a.evidence_key_file)
    if key.hex() == runner.env["BOOKROOM_RELAY_TOKEN"]:
        raise ValueError("independent evidence key required")
    report = execute(runner, a.credential_root, plan, a.authority_pin, a.recipient_pin,
                     run_id=a.run_id, commit=a.commit)
    verify_checkout(HERE.parent, a.commit)
    print(json.dumps(seal(report, key), sort_keys=True))


if __name__ == "__main__":
    main()
