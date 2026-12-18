"""Offline Lenovo Linux Docker planning guard. Never launches Docker or services."""
import json
from pathlib import Path

EXPECTED = {
    "version": 1, "target": "lenovo-linux-docker", "platform": "linux/amd64",
    "startup_hold": True, "model": "qwen3:4b", "paid_api_fallback": False,
    "published_ports": [], "auto_restart": False, "default_network": "none",
    "runtime_uid": 10001, "runtime_gid": 10001, "read_only_root": True,
    "capabilities": [], "no_new_privileges": True, "task_access": "review-only",
    "git_write_access": False, "production_mounts": [],
    "resource_budget": {"container_memory_mib": 512, "pids_limit": 64, "inference_concurrency": 1},
    "required_before_start": [
        "verified-disposable-daemon", "publisher-pinned-images", "isolated-network-runtime-evidence",
        "independent-approval-authority", "private-credential-distribution",
        "encrypted-recovery-and-independent-latest-state-pin", "restricted-model-benchmark",
        "explicit-owner-startup-approval",
    ],
}


def validate(plan):
    # Canonical JSON comparison distinguishes bools from integers and rejects
    # additions and silent removal of any release gate.
    if json.dumps(plan, sort_keys=True, separators=(",", ":"), allow_nan=False) != json.dumps(
            EXPECTED, sort_keys=True, separators=(",", ":"), allow_nan=False):
        raise ValueError("held deployment plan differs from reviewed policy")
    return True


def main():
    path = Path(__file__).with_name("lenovo-held-plan.json")
    validate(json.loads(path.read_text()))
    print("Lenovo held plan validated; no Docker action or production startup permitted")


if __name__ == "__main__":
    main()
