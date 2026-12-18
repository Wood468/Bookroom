"""Synthetic redacted evidence signing and independent verification."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import disposable_runner

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "acceptance"))
from runtime_manifest import seal, verify, read_key, strict_loads
from test_disposable_runner import FakeDocker, CONTEXT, SOCKET, DAEMON, PROJECT, ENV, DIGEST
from disposable_runner import Runner

KEY = b"m"*32
COMMIT = "a"*40
RUN = "e"*64


class RuntimeManifestTests(unittest.TestCase):
    def setUp(self):
        self.evidence = Runner(CONTEXT, SOCKET, DAEMON, PROJECT, ENV, invoke=FakeDocker()).run()
        self.evidence["source_commit"] = COMMIT
        self.envelope = seal(self.evidence, RUN, KEY)

    def verify(self, envelope=None, **overrides):
        args = {"expected_commit": COMMIT, "expected_digest": DIGEST, "expected_project": PROJECT,
                "expected_run_id": RUN, "key": KEY}
        args.update(overrides)
        return verify(self.envelope if envelope is None else envelope, **args)

    def test_signed_evidence_verifies(self):
        self.assertEqual(self.verify(), self.evidence)

    def test_changed_expected_context_rejected(self):
        for field, value in (("expected_commit", "0"*40), ("expected_digest", "0"*64),
                             ("expected_project", "bookroom-acceptance-other"),
                             ("expected_run_id", "1"*64), ("key", b"z"*32)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(**{field: value})

    def test_tampered_signed_evidence_rejected(self):
        for field, value in (("source_commit", "0"*40), ("publisher_digest", "1"*64),
                             ("probe_markers", []), ("limitations", "unrestricted")):
            changed = copy.deepcopy(self.envelope)
            changed["body"]["evidence"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.verify(changed)

    def test_snapshot_is_immutable(self):
        self.evidence["project"] = "bookroom-acceptance-mutated"
        self.assertEqual(self.verify()["project"], PROJECT)

    def test_unknown_fields_and_wrong_network_rejected_at_sealing(self):
        for mutate in (
            lambda e: e.update(secret="do not include"),
            lambda e: e["containers"][0].update(networks=[]),
            lambda e: e["containers"][0].update(status="exited"),
            lambda e: e["networks"].update(other="1"*64),
        ):
            evidence = copy.deepcopy(self.evidence)
            mutate(evidence)
            with self.assertRaises(ValueError):
                seal(evidence, RUN, KEY)

    def test_duplicate_json_and_nonfinite_rejected(self):
        for raw in ('{"body":1,"body":2}', '{"x":NaN}'):
            with self.assertRaises(ValueError):
                strict_loads(raw)

    def test_cli_requires_key_and_run_before_docker_execution(self):
        args = ["runner", "--commit", COMMIT, "--context", CONTEXT,
                "--socket", SOCKET, "--daemon-id", DAEMON, "--project", PROJECT,
                "--execute-synthetic"]
        with patch.object(sys, "argv", args), patch.object(disposable_runner, "verify_checkout"), \
                patch.dict("os.environ", ENV, clear=True), patch.object(disposable_runner.Runner, "run") as run:
            with self.assertRaisesRegex(ValueError, "run challenge"):
                disposable_runner.main()
            run.assert_not_called()

    def test_cli_refuses_reused_relay_key(self):
        args = ["runner", "--commit", COMMIT, "--context", CONTEXT,
                "--socket", SOCKET, "--daemon-id", DAEMON, "--project", PROJECT,
                "--execute-synthetic", "--run-id", RUN, "--evidence-key-file", "/synthetic/key"]
        with patch.object(sys, "argv", args), patch.object(disposable_runner, "verify_checkout"), \
                patch.dict("os.environ", ENV, clear=True), patch.object(disposable_runner, "read_key",
                    return_value=bytes.fromhex(ENV["BOOKROOM_RELAY_TOKEN"])), \
                patch.object(disposable_runner.Runner, "run") as run:
            with self.assertRaisesRegex(ValueError, "must differ"):
                disposable_runner.main()
            run.assert_not_called()

    def test_private_operator_key_file_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            key_file = Path(tmp) / "key"
            key_file.write_text(KEY.hex())
            key_file.chmod(0o600)
            self.assertEqual(read_key(key_file), KEY)
            key_file.chmod(0o644)
            with self.assertRaises(ValueError):
                read_key(key_file)
            key_file.chmod(0o600)
            alias = Path(tmp) / "alias"
            alias.symlink_to(key_file)
            with self.assertRaises(ValueError):
                read_key(alias)
