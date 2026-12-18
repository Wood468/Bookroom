"""Executable orchestration acceptance against a fake Docker CLI, never a daemon."""
import json
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "acceptance"))
from disposable_runner import Runner, verified_snapshot, verify_checkout, COMMANDS, MARKERS
from test_effective_compose import fixture, DIGEST, TOKEN

CONTEXT = "bookroom-disposable-test"
PROJECT = "bookroom-acceptance-test"
SOCKET = "unix:///tmp/disposable-docker.sock"
DAEMON = "independently-recorded-test-id"
IMAGE = "sha256:" + "c"*64
ENV = {"BOOKROOM_PYTHON_DIGEST": DIGEST, "BOOKROOM_RELAY_TOKEN": TOKEN,
       "BOOKROOM_DISPOSABLE_DAEMON_VERIFIED": "YES"}
SOURCE = Path(__file__).resolve().parent


def metadata():
    containers, networks = [], []
    for n, nid in (("worker_net", "d"*64), ("upstream_net", "e"*64)):
        networks.append({"Id": nid, "Name": PROJECT + "_" + n, "Scope": "local", "Internal": True,
                         "Driver": "bridge", "Labels": {"com.docker.compose.project": PROJECT}, "Containers": {}})
    for service, cid, selected in (("relay", "1"*64, networks), ("ollama", "2"*64, [networks[1]]),
                                   ("probe", "3"*64, [networks[0]])):
        containers.append({"Id": cid, "Image": IMAGE,
            "Config": {"Image": "python@sha256:" + DIGEST, "Cmd": COMMANDS[service],
                       "WorkingDir": "/app", "User": "10001:10001", "Labels": {"com.docker.compose.project": PROJECT,
                                                           "com.docker.compose.service": service}},
            "State": {"Status": "exited" if service == "probe" else "running", "ExitCode": 0},
            "HostConfig": {"Privileged": False, "ReadonlyRootfs": True, "CapDrop": ["ALL"],
                           "SecurityOpt": ["no-new-privileges:true"], "PidsLimit": 64,
                           "Memory": 134217728, "NetworkMode": PROJECT + "_worker_net"},
            "Mounts": [{"Type": "bind", "Source": str(SOURCE), "Destination": "/app", "RW": False}],
            "NetworkSettings": {"Networks": {n["Name"]: {"NetworkID": n["Id"]} for n in selected}}})
        if service != "probe":
            for n in selected:
                n["Containers"][cid] = {}
    for c in containers:
        service = c["Config"]["Labels"]["com.docker.compose.service"]
        c["Config"]["Env"] = ["PATH=/usr/local/bin:/usr/bin:/bin"]
        if service in {"relay", "probe"}:
            c["Config"]["Env"].append("BOOKROOM_RELAY_TOKEN=" + TOKEN)
        if service == "probe":
            c["Config"]["Env"].extend(["BOOKROOM_DISPOSABLE_DAEMON_VERIFIED=YES", "BOOKROOM_LOCAL_MODEL=qwen3:4b"])
    return containers, networks


class FakeDocker:
    def __init__(self):
        self.calls = []
        self.started = False
        self.daemon = DAEMON
        self.contents = ""
        self.net_names = "bridge\nhost\nnone\n"
        self.containers, self.networks = metadata()
        self.config = fixture()
        for s in self.config["services"].values():
            s["volumes"][0]["source"] = str(SOURCE)
        self.image = {"Id": IMAGE, "RepoDigests": ["python@sha256:" + DIGEST],
                      "Os": "linux", "Architecture": "amd64", "Config": {"Env": ["PATH=/usr/local/bin:/usr/bin:/bin"]}}
        self.logs = "\n".join(MARKERS) + "\n"

    def __call__(self, command, **kwargs):
        assert command[:3] == ["docker", "--context", CONTEXT]
        args = command[3:]
        self.calls.append(args)
        if args[:2] == ["context", "inspect"]:
            output = json.dumps([{"Name": CONTEXT, "Endpoints": {"docker": {"Host": SOCKET}}}])
        elif args[0] == "info":
            output = self.daemon
        elif args == ["ps", "-aq"]:
            output = self.contents
        elif args[:2] == ["network", "ls"]:
            output = self.net_names
        elif args[:2] == ["image", "inspect"]:
            output = json.dumps([self.image])
        elif args[0] == "compose":
            if args[-3:] == ["config", "--format", "json"]:
                output = json.dumps(self.config)
            elif args[-5:] == ["up", "-d", "--no-build", "--pull", "never"]:
                self.started = True
                output = ""
            else:
                raise AssertionError(args)
        elif args[0] == "ps" and self.started:
            output = "\n".join(c["Id"] for c in self.containers)
        elif args[0] == "inspect" and self.started:
            output = json.dumps(self.containers)
        elif args[:2] == ["network", "inspect"] and self.started:
            output = json.dumps(self.networks)
        elif args[0] == "logs" and self.started:
            output = self.logs
        else:
            raise AssertionError(args)
        return subprocess.CompletedProcess(command, 0, output, "")


class DisposableRunnerTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDocker()

    def runner(self, env=ENV, context=CONTEXT, socket=SOCKET):
        return Runner(context, socket, DAEMON, PROJECT, env, invoke=self.fake)

    def test_end_to_end_redacted_evidence_no_pull(self):
        result = self.runner().run()
        self.assertTrue(self.fake.started)
        self.assertEqual(result["publisher_digest"], DIGEST)
        self.assertEqual(result["probe_markers"], list(MARKERS))
        self.assertNotIn(TOKEN, json.dumps(result))
        self.assertEqual(len(result["containers"]), 3)

    def test_preflight_never_starts(self):
        self.assertEqual(self.runner().check(), IMAGE)
        self.assertFalse(self.fake.started)

    def test_wrong_identity_stops_before_up(self):
        self.fake.daemon = "different"
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_nonempty_daemon_stops_before_up(self):
        self.fake.contents = "unrelated"
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_unknown_network_stops_before_up(self):
        self.fake.net_names += "other\n"
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_unpinned_image_stops_before_up(self):
        self.fake.image["RepoDigests"] = []
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_wrong_source_mount_stops_before_up(self):
        self.fake.config["services"]["relay"]["volumes"][0]["source"] = "/tmp/untrusted/bookroom_local_ai"
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_default_context_and_socket_refused(self):
        for context, socket in (("default", SOCKET), (CONTEXT, "unix:///var/run/docker.sock")):
            with self.assertRaises(ValueError):
                self.runner(context=context, socket=socket)
        self.assertEqual(self.fake.calls, [])

    def test_environment_overrides_refused(self):
        for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "COMPOSE_FILE"):
            with self.assertRaises(ValueError):
                self.runner({**ENV, key: "override"})
        self.assertEqual(self.fake.calls, [])

    def test_exact_checkout_and_untracked_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                return subprocess.run(["git", "-C", tmp, *args], capture_output=True,
                                      text=True, check=True, timeout=10).stdout.strip()
            git("init", "-q")
            (Path(tmp) / "source.py").write_text("print('synthetic')\n")
            git("add", "source.py")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
            sha = git("rev-parse", "HEAD")
            self.assertEqual(verify_checkout(tmp, sha), sha)
            with self.assertRaises(ValueError):
                verify_checkout(tmp, "0"*40)
            (Path(tmp) / "unexpected.py").write_text("pass\n")
            with self.assertRaises(ValueError):
                verify_checkout(tmp, sha)

    def test_missing_probe_marker_rejected(self):
        self.fake.logs = MARKERS[0]
        with self.assertRaises(ValueError):
            self.runner().run()

    def test_wrong_runtime_mount_command_and_network_membership_rejected(self):
        for mutate in (
            lambda cs, ns: cs[0]["Mounts"][0].update(Source="/tmp/other"),
            lambda cs, ns: cs[0]["Config"].update(Cmd=["unexpected"]),
            lambda cs, ns: cs[0]["Config"].update(User="0:0"),
            lambda cs, ns: cs[0]["HostConfig"].update(CapAdd=["NET_ADMIN"]),
            lambda cs, ns: cs[0]["NetworkSettings"]["Networks"][ns[0]["Name"]].update(NetworkID=ns[1]["Id"]),
            lambda cs, ns: ns[0]["Containers"].update({"f"*64: {}}),
            lambda cs, ns: ns[0]["Containers"].clear(),
            lambda cs, ns: cs[2]["State"].update(ExitCode=1),
        ):
            containers, networks = metadata()
            mutate(containers, networks)
            with self.assertRaises(ValueError):
                verified_snapshot(PROJECT, containers, networks, IMAGE, DIGEST, SOURCE)

    def test_runtime_role_env_token_leak_rejected(self):
        self.fake.containers[1]["Config"]["Env"].append("BOOKROOM_RELAY_TOKEN=" + TOKEN)
        with self.assertRaises(ValueError):
            self.runner().run()

    def test_runtime_duplicate_environment_rejected(self):
        self.fake.containers[0]["Config"]["Env"].append("BOOKROOM_RELAY_TOKEN=" + TOKEN)
        with self.assertRaises(ValueError):
            self.runner().run()

    def test_wrong_image_platform_refused_before_up(self):
        self.fake.image["Architecture"] = "arm64"
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_unexpected_base_image_environment_refused_before_up(self):
        self.fake.image["Config"]["Env"].append("BOOKROOM_RELAY_TOKEN=" + TOKEN)
        with self.assertRaises(ValueError):
            self.runner().run()
        self.assertFalse(self.fake.started)

    def test_auto_restart_rejected_by_runtime_inspection(self):
        self.fake.containers[0]["HostConfig"]["RestartPolicy"] = {"Name": "always"}
        with self.assertRaises(ValueError):
            self.runner().run()
