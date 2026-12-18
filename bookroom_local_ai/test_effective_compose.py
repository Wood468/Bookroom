"""Offline synthetic resolved-Compose acceptance, no Docker daemon."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "acceptance"))
from validate_effective_compose import validate_resolved, COMMANDS

DIGEST = "a" * 64
TOKEN = "b" * 64

def fixture():
    services = {}
    for name, nets in {
        "relay": ["worker_net", "upstream_net"],
        "ollama": ["upstream_net"],
        "probe": ["worker_net"],
    }.items():
        services[name] = {
            "image": "python@sha256:" + DIGEST,
            "command": COMMANDS[name][:], "working_dir": "/app",
            "user": "10001:10001", "read_only": True, "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "pids_limit": 64, "mem_limit": 134217728,
            "networks": {n: None for n in nets},
            "volumes": [{"type": "bind", "source": "/tmp/bookroom_local_ai",
                         "target": "/app", "read_only": True}],
            "environment": ({"BOOKROOM_RELAY_TOKEN": TOKEN}
                            if name != "ollama" else {}),
        }
    services["probe"]["environment"]["BOOKROOM_DISPOSABLE_DAEMON_VERIFIED"] = "YES"
    services["probe"]["environment"]["BOOKROOM_LOCAL_MODEL"] = "qwen3:4b"
    return {"services": services, "networks": {
        "worker_net": {"internal": True},
        "upstream_net": {"internal": True},
    }}


class EffectiveComposeTests(unittest.TestCase):
    def test_expected_synthetic_topology(self):
        self.assertTrue(validate_resolved(fixture(), DIGEST, TOKEN))

    def test_security_mutations_fail_closed(self):
        changes = [
            ("relay", "ports", [{"target": 8000, "published": "8000"}]),
            ("relay", "privileged", True),
            ("relay", "user", "0:0"),
            ("relay", "restart", "always"),
            ("relay", "read_only", False),
            ("relay", "cap_drop", []),
            ("relay", "cap_add", ["NET_ADMIN"]),
            ("relay", "security_opt", []),
            ("relay", "network_mode", "host"),
            ("relay", "pid", "host"),
            ("relay", "devices", ["/dev/sda"]),
            ("relay", "pids_limit", 0),
            ("relay", "mem_limit", 0),
            ("relay", "image", "python:latest"),
            ("relay", "entrypoint", ["/bin/sh"]),
            ("relay", "command", ["sh", "-c", "echo unexpected"]),
            ("relay", "working_dir", "/tmp"),
            ("relay", "security_opt", ["no-new-privileges:true", "seccomp:unconfined"]),
            ("relay", "environment", {"BOOKROOM_RELAY_TOKEN": TOKEN, "UNEXPECTED": "1"}),
            ("probe", "environment", {"BOOKROOM_RELAY_TOKEN": TOKEN}),
            ("probe", "use_api_socket", True),
            ("probe", "post_start", [{"command": "echo unexpected"}]),
            ("ollama", "env_file", ["/tmp/unexpected"]),
            ("probe", "networks", {"worker_net": None, "upstream_net": None}),
            ("ollama", "environment", {"BOOKROOM_RELAY_TOKEN": TOKEN}),
            ("probe", "volumes", [{"type": "bind", "source": "/tmp/bookroom_local_ai",
                                    "target": "/app", "read_only": False}]),
        ]
        for name, field, value in changes:
            with self.subTest(service=name, field=field):
                data = fixture()
                data["services"][name][field] = value
                with self.assertRaises(ValueError):
                    validate_resolved(data, DIGEST, TOKEN)

    def test_network_and_service_mutations_fail_closed(self):
        for field, value in [
            ("internal", False), ("external", True),
        ]:
            with self.subTest(field=field):
                data = fixture()
                data["networks"]["worker_net"][field] = value
                with self.assertRaises(ValueError):
                    validate_resolved(data, DIGEST, TOKEN)
        data = fixture()
        data["services"]["unexpected"] = copy.deepcopy(data["services"]["relay"])
        with self.assertRaises(ValueError):
            validate_resolved(data, DIGEST, TOKEN)

    def test_wrong_token_and_digest_fail_closed(self):
        for digest, token in [(DIGEST, "c" * 64), ("c" * 64, TOKEN),
                              ("invalid", TOKEN), (DIGEST, "invalid")]:
            with self.subTest(digest=digest, token=token):
                with self.assertRaises(ValueError):
                    validate_resolved(fixture(), digest, token)


if __name__ == "__main__":
    unittest.main()
