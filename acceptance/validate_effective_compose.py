"""Fail-closed inspection of resolved Docker Compose JSON, without starting Docker.

Input must come from 'docker compose config --format json' in an independently
verified disposable environment. This check does NOT attest the Docker daemon.
"""
import json
import os
import shlex
import re
import sys
from pathlib import Path

SERVICES = {"relay", "ollama", "probe"}
NETWORKS = {"worker_net", "upstream_net"}
EXPECTED = {
    "relay": {"worker_net", "upstream_net"},
    "ollama": {"upstream_net"},
    "probe": {"worker_net"},
}
COMMANDS = {
    "relay": ["python", "-u", "/app/relay.py"],
    "ollama": ["python", "-u", "/app/synthetic_ollama.py"],
    "probe": ["sh", "-c", "python -u /app/acceptance_probe.py && python -u /app/network_isolation_probe.py"],
}
HEX = re.compile(r"^[0-9a-f]{64}$")


def validate_resolved(config, digest, token):
    if isinstance(config, str):
        config = json.loads(config)
    if not isinstance(config, dict):
        raise ValueError("Compose configuration must be an object")
    if not HEX.fullmatch(digest) or not HEX.fullmatch(token):
        raise ValueError("verified digest and disposable relay token required")
    services = config.get("services")
    networks = config.get("networks")
    if not isinstance(services, dict) or set(services) != SERVICES:
        raise ValueError("unexpected Compose services")
    if not isinstance(networks, dict) or len(networks) != 2:
        raise ValueError("exactly two private networks required")
    # Compose prefixes network names with the project name. Compare service
    # network keys to the declared network keys, never their display names.
    keys = set(networks)
    if not all(isinstance(n, dict) and n.get("internal") is True
               and n.get("external") is not True and n.get("driver", "bridge") == "bridge"
               and not n.get("driver_opts") for n in networks.values()):
        raise ValueError("all networks must be internal and non-external")
    # Resolve logical networks by the names from the template. Reject renamed
    # networks instead of accepting a topology we did not review.
    if keys != NETWORKS:
        raise ValueError("unexpected network identities")
    for name, service in services.items():
        if not isinstance(service, dict):
            raise ValueError("invalid service")
        if service.get("image") != "python@sha256:" + digest:
            raise ValueError("image not pinned to verified digest")
        if service.get("user") != "10001:10001":
            raise ValueError("non-root runtime UID and GID required")
        if service.get("privileged", False) or service.get("read_only") is not True:
            raise ValueError("privileged or writable container")
        if service.get("network_mode") or service.get("pid") or service.get("ipc"):
            raise ValueError("host or alternate namespace forbidden")
        if service.get("ports") or service.get("extra_hosts") or service.get("devices"):
            raise ValueError("ports, hosts and devices forbidden")
        if service.get("cap_add") or set(service.get("cap_drop", [])) != {"ALL"}:
            raise ValueError("capability policy mismatch")
        if service.get("security_opt") != ["no-new-privileges:true"]:
            raise ValueError("no-new-privileges missing")
        if service.get("pids_limit") != 64:
            raise ValueError("PID limit mismatch")
        if service.get("mem_limit") not in ("128m", 134217728):
            raise ValueError("memory limit mismatch")
        actual = service.get("networks")
        if not isinstance(actual, dict) or set(actual) != EXPECTED[name]:
            raise ValueError("unexpected service network topology")
        command = service.get("command")
        if isinstance(command, str):
            command = shlex.split(command)
        if command != COMMANDS[name] or service.get("working_dir") != "/app":
            raise ValueError("unexpected synthetic command or working directory")
        if any(service.get(key) for key in ("env_file", "secrets", "configs", "volumes_from",
                                           "credential_spec", "privileged", "use_api_socket",
                                           "runtime", "post_start", "pre_stop")):
            raise ValueError("unexpected runtime injection or lifecycle hook")
        if service.get("restart") not in (None, "no"):
            raise ValueError("automatic restart forbidden")
        if service.get("entrypoint") or service.get("build"):
            raise ValueError("unexpected build or entrypoint")
        mounts = service.get("volumes")
        if not isinstance(mounts, list) or len(mounts) != 1:
            raise ValueError("exactly one source mount required")
        mount = mounts[0]
        if (not isinstance(mount, dict) or mount.get("type") != "bind"
                or mount.get("target") != "/app" or mount.get("read_only") is not True):
            raise ValueError("read-only application bind mount required")
        if not isinstance(mount.get("source"), str) or not mount["source"].endswith("/bookroom_local_ai"):
            raise ValueError("unexpected source mount")
        env = service.get("environment", {})
        if not isinstance(env, dict):
            raise ValueError("environment must be an object")
        expected_env = {"BOOKROOM_RELAY_TOKEN": token} if name in ("relay", "probe") else {}
        if name == "probe":
            expected_env["BOOKROOM_DISPOSABLE_DAEMON_VERIFIED"] = "YES"
            expected_env["BOOKROOM_LOCAL_MODEL"] = "qwen3:4b"
        if env != expected_env:
            raise ValueError("unexpected environment or relay token mismatch")
    return True


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_effective_compose.py RESOLVED.json|-")
    if os.environ.get("BOOKROOM_DISPOSABLE_DAEMON_VERIFIED") != "YES":
        raise SystemExit("disposable daemon attestation required")
    # Read secrets from existing environment, never command-line arguments.
    data = sys.stdin.read() if sys.argv[1] == "-" else Path(sys.argv[1]).read_text()
    validate_resolved(data, os.environ.get("BOOKROOM_PYTHON_DIGEST", ""),
                      os.environ.get("BOOKROOM_RELAY_TOKEN", ""))
    print("Resolved Compose policy passed; daemon isolation NOT attested")


if __name__ == "__main__":
    main()
