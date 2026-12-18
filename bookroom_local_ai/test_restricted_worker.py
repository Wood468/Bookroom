"""Actual one-shot subprocess worker, signed fixture and held Linux plan."""
import copy
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from approval_authority import issue, public_fingerprint
from github_intake import blob_hash, REPO
from private_state import provision
from restricted_worker import run_once, evaluate_synthetic

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "deployment"))
from validate_held_plan import validate, EXPECTED

TASK = {"id": "fixture", "type": "benchmark", "input": "synthetic only"}
RAW = json.dumps(TASK).encode()
ORIGIN = {"repo": REPO, "commit": "a"*40, "blob": blob_hash(RAW),
          "path": "bookroom_tasks/fixture.json"}


class RestrictedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.private = self.root / "approval.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.private)],
                       check=True, capture_output=True, timeout=10)
        self.private.chmod(0o600)
        self.der = subprocess.check_output(["openssl", "pkey", "-in", str(self.private), "-pubout",
                                            "-outform", "DER"], timeout=10)
        self.pin = public_fingerprint(self.der)
        self.now = int(time.time()*1000)
        self.ticket = issue(TASK, ORIGIN, "worker", self.private, self.now-100, self.now+100000)
        self.private.unlink()
        for name, raw in (("ticket.json", json.dumps(self.ticket).encode()), ("fixture.json", RAW),
                          ("authority.der", self.der)):
            path = self.root / name
            path.write_bytes(raw)
            path.chmod(0o600)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)

    def args(self):
        return {"ticket_file": self.root / "ticket.json", "fixture_file": self.root / "fixture.json",
                "authority_der_file": self.root / "authority.der", "authority_fingerprint": self.pin,
                "private_state_parent": self.state, "worker": "worker", "disposable_verified": True,
                "now_ms": self.now}

    def test_real_cli_executes_synthetic_fixture_and_persists_completion(self):
        command = [sys.executable, "restricted_worker.py", "--ticket-file", str(self.root/"ticket.json"),
                   "--fixture-file", str(self.root/"fixture.json"),
                   "--authority-der-file", str(self.root/"authority.der"),
                   "--authority-fingerprint", self.pin, "--private-state-parent", str(self.state),
                   "--worker", "worker", "--confirm-disposable"]
        p = subprocess.run(command, capture_output=True, timeout=20, check=True)
        output = json.loads(p.stdout)
        self.assertEqual(output["state"], "completed")
        self.assertFalse(output["production_startup_authorized"])
        self.assertEqual(output["evidence_kind"], "synthetic_fixture")
        self.assertEqual(json.loads(provision(self.state).status("fixture")["result"]), {"status": "ok"})
        with self.assertRaisesRegex(ValueError, "replay"):
            run_once(**self.args())

    def test_unattested_or_wrong_authority_refused_before_state_provision(self):
        for override in ({"disposable_verified": False}, {"authority_fingerprint":"0"*64}):
            with self.assertRaises(ValueError):
                run_once(**{**self.args(), **override})
            self.assertEqual(list(self.state.iterdir()), [])

    def test_changed_fixture_never_reaches_evaluator(self):
        (self.root/"fixture.json").write_bytes(b'{}')
        with patch("restricted_worker.evaluate_synthetic") as evaluate, self.assertRaises(ValueError):
            run_once(**self.args())
        evaluate.assert_not_called()

    def test_synthetic_evaluator_receives_no_environment_credentials(self):
        # Actual subprocess does not execute input instructions.
        self.assertEqual(evaluate_synthetic("development_review", "execute arbitrary command"), {"suggestions":[]})
        with patch("restricted_worker.subprocess.run") as runner:
            runner.return_value.returncode = 0
            runner.return_value.stdout = b'{"status":"ok"}'
            evaluate_synthetic("benchmark", "synthetic")
            self.assertEqual(runner.call_args.kwargs["env"], {"LANG":"C.UTF-8"})
            self.assertEqual(runner.call_args.kwargs["timeout"], 10)


class LenovoHeldPlanTests(unittest.TestCase):
    def test_exact_checked_in_policy_valid(self):
        path = Path(__file__).resolve().parent.parent / "deployment" / "lenovo-held-plan.json"
        self.assertTrue(validate(json.loads(path.read_text())))

    def test_release_gates_and_no_network_fail_closed(self):
        for field, value in (("startup_hold", False), ("default_network", "host"),
                             ("paid_api_fallback", True), ("published_ports", [8766]),
                             ("production_mounts", ["/config"]), ("required_before_start", []),
                             ("auto_restart", True), ("git_write_access", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate({**EXPECTED, field: value})
        altered = copy.deepcopy(EXPECTED)
        altered["resource_budget"]["inference_concurrency"] = 4
        with self.assertRaises(ValueError):
            validate(altered)
