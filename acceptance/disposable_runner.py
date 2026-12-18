"""Synthetic-only disposable Docker orchestration; never a production launcher.

The operator must independently verify the daemon, socket, and image before use.
No implicit Docker context, image pulls, builds, production entrypoint or secrets
in output. The CLI intentionally leaves the project for manual inspection.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# A clean reviewed source bind must not gain local Python bytecode artifacts.
sys.dont_write_bytecode = True

from security_preflight import validate_env, validate_compose
from validate_effective_compose import validate_resolved, COMMANDS
from runtime_evidence import PROJECT
from runtime_manifest import read_key, seal, HEX

HERE = Path(__file__).resolve().parent
CONTEXT = re.compile(r"bookroom-disposable-[a-z0-9-]{1,40}")
ID = re.compile(r"[a-f0-9]{64}")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
SERVICES = {"relay", "ollama", "probe"}
MARKERS = (
    "Synthetic authenticated relay acceptance passed",
    "Disposable active egress and DNS probes passed; additional daemon evidence required",
)


def verify_checkout(root, expected_commit):
    """Require an exact, clean Git checkout including no ignored artifacts."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise ValueError("full source commit required")
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, check=True, timeout=15).stdout.strip()
    if git("rev-parse", "HEAD") != expected_commit:
        raise ValueError("source commit mismatch")
    if git("status", "--porcelain=v1", "--untracked-files=all", "--ignored"):
        raise ValueError("source checkout contains modifications or extra files")
    return expected_commit


def single(rows):
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("expected exactly one inspected object")
    return rows[0]


def verified_image(image, digest):
    if not IMAGE_ID.fullmatch(str(image.get("Id", ""))):
        raise ValueError("immutable image ID required")
    names = {"python@sha256:" + digest, "docker.io/library/python@sha256:" + digest}
    if not names.intersection(image.get("RepoDigests") or []):
        raise ValueError("local image does not match publisher digest")
    return image["Id"]


def parse_env(values):
    if not isinstance(values, list):
        raise ValueError("invalid inspected environment")
    result = {}
    for item in values:
        if not isinstance(item, str) or "=" not in item:
            raise ValueError("invalid environment entry")
        key, value = item.split("=", 1)
        if not key or key in result:
            raise ValueError("ambiguous runtime environment")
        result[key] = value
    return result


def verified_snapshot(project, containers, networks, image_id, digest, source, *, relay_token=None, image_env=None):
    """Validate raw inspect metadata locally, return only redacted evidence."""
    if not PROJECT.fullmatch(project) or not IMAGE_ID.fullmatch(image_id):
        raise ValueError("invalid project or image identity")
    if len(containers) != 3 or len(networks) != 2:
        raise ValueError("unexpected object counts")
    by_name = {}
    for network in networks:
        name = network.get("Name")
        if name not in {project + "_worker_net", project + "_upstream_net"} or name in by_name:
            raise ValueError("unexpected or duplicate network")
        if (not ID.fullmatch(str(network.get("Id", ""))) or network.get("Internal") is not True
                or network.get("Driver") != "bridge" or network.get("Scope") != "local"
                or network.get("Labels", {}).get("com.docker.compose.project") != project):
            raise ValueError("network identity or isolation mismatch")
        by_name[name] = network
    if len({n["Id"] for n in networks}) != 2:
        raise ValueError("network IDs must differ")
    result = []
    seen = set()
    ids = set()
    peers = {name: set() for name in by_name}
    for c in containers:
        config, host, state = c["Config"], c["HostConfig"], c["State"]
        labels = config.get("Labels") or {}
        service, cid = labels.get("com.docker.compose.service"), c.get("Id")
        if (labels.get("com.docker.compose.project") != project or service not in SERVICES
                or service in seen or not ID.fullmatch(str(cid)) or cid in ids):
            raise ValueError("container identity mismatch")
        seen.add(service)
        ids.add(cid)
        if (c.get("Image") != image_id or config.get("Image") != "python@sha256:" + digest
                or config.get("User") != "10001:10001"
                or config.get("Cmd") != COMMANDS[service] or config.get("WorkingDir") != "/app"):
            raise ValueError("runtime image or command mismatch")
        if relay_token is not None:
            expected_env = dict(image_env or {})
            if service in {"relay", "probe"}:
                expected_env["BOOKROOM_RELAY_TOKEN"] = relay_token
            if service == "probe":
                expected_env.update(BOOKROOM_DISPOSABLE_DAEMON_VERIFIED="YES", BOOKROOM_LOCAL_MODEL="qwen3:4b")
            if parse_env(config.get("Env")) != expected_env:
                raise ValueError("runtime environment differs from approved image and role policy")
        if config.get("Entrypoint"):
            raise ValueError("unexpected runtime entrypoint")
        if host.get("RestartPolicy", {}).get("Name", "no") not in ("", "no"):
            raise ValueError("automatic container restart forbidden")
        if service == "probe":
            if state.get("Status") != "exited" or state.get("ExitCode") != 0:
                raise ValueError("probe not completed")
        elif state.get("Status") != "running":
            raise ValueError("synthetic service not running")
        if (host.get("Privileged") is not False or host.get("ReadonlyRootfs") is not True
                or host.get("CapDrop") != ["ALL"] or host.get("CapAdd")
                or host.get("SecurityOpt") != ["no-new-privileges:true"]
                or host.get("PidsLimit") != 64 or host.get("Memory") != 134217728
                or host.get("PortBindings") or host.get("PublishAllPorts")
                or host.get("Devices") or host.get("DeviceRequests") or host.get("VolumesFrom")
                or host.get("PidMode") or host.get("IpcMode") == "host"
                or host.get("NetworkMode") == "host"):
            raise ValueError("runtime privilege or resource policy mismatch")
        settings = c["NetworkSettings"]
        if any((settings.get("Ports") or {}).values()):
            raise ValueError("published ports")
        mounts = c.get("Mounts", [])
        if len(mounts) != 1:
            raise ValueError("unexpected mounts")
        mount = mounts[0]
        if (mount.get("Type") != "bind" or mount.get("Source") != str(source)
                or mount.get("Destination") != "/app" or mount.get("RW") is not False):
            raise ValueError("unexpected source mount")
        expected = {"relay": {"worker_net", "upstream_net"}, "ollama": {"upstream_net"},
                    "probe": {"worker_net"}}[service]
        actual = settings.get("Networks") or {}
        names = {project + "_" + n for n in expected}
        if set(actual) != names:
            raise ValueError("unexpected runtime network topology")
        for name, attachment in actual.items():
            if attachment.get("NetworkID") != by_name[name]["Id"]:
                raise ValueError("cross-container network identity mismatch")
            # Exited probe may no longer appear in daemon endpoint membership.
            if service != "probe":
                peers[name].add(cid)
        result.append({"service": service, "id": cid, "image_id": image_id,
                       "networks": sorted(actual), "status": state["Status"]})
    for name, network in by_name.items():
        attached = set((network.get("Containers") or {}).keys())
        probe_ids = {c["id"] for c in result if c["service"] == "probe" and name in c["networks"]}
        if not peers[name] <= attached <= peers[name] | probe_ids:
            raise ValueError("runtime network contains unexpected or missing peer")
    return {"project": project, "containers": sorted(result, key=lambda c: c["service"]),
            "networks": {name: n["Id"] for name, n in sorted(by_name.items())},
            "image_id": image_id, "publisher_digest": digest}


class Runner:
    def __init__(self, context, expected_socket, expected_daemon, project, env, invoke=None):
        validate_env(env)
        if not CONTEXT.fullmatch(context) or not PROJECT.fullmatch(project):
            raise ValueError("dedicated disposable context and project required")
        if (not expected_socket.startswith("unix:///") or
                Path(expected_socket.removeprefix("unix://")).resolve() in
                {Path("/var/run/docker.sock").resolve(), Path("/run/docker.sock").resolve()}):
            raise ValueError("explicit non-default disposable Unix socket required")
        if not expected_daemon or any(c in expected_daemon for c in "\r\n"):
            raise ValueError("independently recorded daemon identity required")
        if any(env.get(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")):
            raise ValueError("Docker endpoint overrides forbidden")
        if any(k.startswith("COMPOSE_") for k in env):
            raise ValueError("Compose environment overrides forbidden")
        self.context, self.socket, self.daemon, self.project = context, expected_socket, expected_daemon, project
        self.env = dict(env)
        self.invoke = invoke or subprocess.run
        self.digest = env["BOOKROOM_PYTHON_DIGEST"]
        self.image = "python@sha256:" + self.digest
        self.source = (HERE.parent / "bookroom_local_ai").resolve()
        validate_compose((HERE / "compose.yaml").read_text())

    def call(self, *args, timeout=30):
        # Do not print subprocess stderr/stdout on error: Compose may expose tokens.
        p = self.invoke(["docker", "--context", self.context, *args], env=self.env,
                        capture_output=True, text=True, timeout=timeout, check=False)
        if p.returncode:
            raise RuntimeError("disposable Docker command failed")
        return p.stdout

    def identity(self):
        context = single(json.loads(self.call("context", "inspect", self.context)))
        if context.get("Name") != self.context or context.get("Endpoints", {}).get("docker", {}).get("Host") != self.socket:
            raise ValueError("disposable context endpoint mismatch")
        if self.call("info", "--format", "{{.ID}}").strip() != self.daemon:
            raise ValueError("disposable daemon identity mismatch")

    def compose(self, *args, timeout=30):
        return self.call("compose", "--env-file", "/dev/null", "--project-directory", str(HERE),
                         "-p", self.project, "-f", str(HERE / "compose.yaml"), *args, timeout=timeout)

    def check(self):
        self.identity()
        if self.call("ps", "-aq").strip():
            raise ValueError("disposable daemon must contain no existing containers")
        if set(self.call("network", "ls", "--format", "{{.Name}}").split()) != {"bridge", "host", "none"}:
            raise ValueError("disposable daemon has unexpected pre-existing networks")
        image = single(json.loads(self.call("image", "inspect", self.image)))
        image_id = verified_image(image, self.digest)
        if image.get("Os") != "linux" or image.get("Architecture") != "amd64":
            raise ValueError("reviewed Linux amd64 image required")
        config_image = image.get("Config") or {}
        if config_image.get("Entrypoint"):
            raise ValueError("base image entrypoint forbidden")
        self.image_env = parse_env(config_image.get("Env"))
        if any(k.startswith("BOOKROOM_") for k in self.image_env):
            raise ValueError("base image contains unexpected application environment")
        config = json.loads(self.compose("config", "--format", "json"))
        validate_resolved(config, self.digest, self.env["BOOKROOM_RELAY_TOKEN"])
        for service in config["services"].values():
            if service["volumes"][0]["source"] != str(self.source):
                raise ValueError("resolved source mount does not match reviewed checkout")
        return image_id

    def run(self, wait_seconds=90):
        image_id = self.check()
        self.identity()
        self.compose("up", "-d", "--no-build", "--pull", "never", timeout=120)
        deadline = time.monotonic() + wait_seconds
        while True:
            self.identity()
            ids = self.call("ps", "-aq", "--no-trunc", "--filter",
                            "label=com.docker.compose.project=" + self.project).split()
            if len(ids) != 3 or len(set(ids)) != 3 or not all(ID.fullmatch(i) for i in ids):
                raise ValueError("expected three full container identities")
            containers = json.loads(self.call("inspect", *ids))
            if {c.get("Id") for c in containers} != set(ids):
                raise ValueError("container inspection identity mismatch")
            probes = [c for c in containers if c.get("Config", {}).get("Labels", {}).get("com.docker.compose.service") == "probe"]
            probe = single(probes)
            if probe.get("State", {}).get("Status") == "exited":
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("disposable probe deadline exceeded")
            time.sleep(0.5)
        net_ids = {n.get("NetworkID") for c in containers for n in c.get("NetworkSettings", {}).get("Networks", {}).values()}
        if len(net_ids) != 2 or not all(ID.fullmatch(str(n)) for n in net_ids):
            raise ValueError("invalid network identities")
        networks = json.loads(self.call("network", "inspect", *sorted(net_ids)))
        evidence = verified_snapshot(self.project, containers, networks, image_id, self.digest, self.source,
                                     relay_token=self.env["BOOKROOM_RELAY_TOKEN"], image_env=self.image_env)
        logs = self.call("logs", probe["Id"])
        if any(marker not in logs.splitlines() for marker in MARKERS):
            raise ValueError("required synthetic probe markers absent")
        self.identity()
        evidence["probe_markers"] = list(MARKERS)
        evidence["limitations"] = "Operator daemon and image attestation still required; sampled probes do not prove absolute isolation"
        return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True, help="full independently reviewed source commit")
    parser.add_argument("--context", required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--daemon-id", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--execute-synthetic", action="store_true")
    parser.add_argument("--run-id", help="separately recorded 32-byte hex challenge")
    parser.add_argument("--evidence-key-file", help="independent operator-only 0600 hexadecimal key file")
    args = parser.parse_args()
    verify_checkout(HERE.parent, args.commit)
    runner = Runner(args.context, args.socket, args.daemon_id, args.project, os.environ)
    if args.execute_synthetic:
        if not args.run_id or not HEX.fullmatch(args.run_id) or not args.evidence_key_file:
            raise ValueError("independent run challenge and evidence key required")
        key = read_key(args.evidence_key_file)
        if key.hex() == runner.env["BOOKROOM_RELAY_TOKEN"]:
            raise ValueError("evidence key must differ from relay token")
        evidence = runner.run()
        verify_checkout(HERE.parent, args.commit)
        evidence["source_commit"] = args.commit
        print(json.dumps(seal(evidence, args.run_id, key), indent=2, sort_keys=True))
    else:
        runner.check()
        print("Disposable preflight passed; no containers started")


if __name__ == "__main__":
    main()
