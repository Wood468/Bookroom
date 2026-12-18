"""Use real ephemeral Ed25519 keys; no GitHub network or write operations."""
import base64
import copy
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from approval_authority import issue, verify, public_fingerprint
from github_intake import blob_hash, decode_contents, fetch_task, bound_digest, REPO
from github_delegation import GitHubDelegation
from private_state import provision

TASK = {"id": "synthetic", "type": "benchmark", "input": "example"}
RAW = json.dumps(TASK).encode()
ORIGIN = {"repo": REPO, "commit": "a"*40, "blob": blob_hash(RAW),
          "path": "bookroom_tasks/synthetic.json"}
TOKEN = "synthetic_read_only_token"
RESPONSE = {"type": "file", "encoding": "base64", "path": ORIGIN["path"], "sha": ORIGIN["blob"],
            "size": len(RAW), "content": base64.b64encode(RAW).decode()}


class GitHubIntakeTests(unittest.TestCase):
    def test_content_verified_against_exact_bytes(self):
        self.assertEqual(decode_contents(RESPONSE, ORIGIN), TASK)

    def test_tampered_file_rejected(self):
        for fields in ({"sha": "0"*40}, {"size": len(RAW)+1}, {"content": base64.b64encode(b"{}").decode()},
                       {"path": "other.json"}, {"type": "symlink"}, {"encoding": "none"}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                decode_contents({**RESPONSE, **fields}, ORIGIN)

    def test_origin_restrictions_before_network(self):
        for origin in ({**ORIGIN, "repo": "other/repo"}, {**ORIGIN, "commit": "main"},
                       {**ORIGIN, "path": "../secret"}, {**ORIGIN, "blob": "bad"}):
            with patch("github_intake.urllib.request.build_opener") as opener, self.assertRaises(ValueError):
                fetch_task(origin, TOKEN)
            opener.assert_not_called()

    def test_read_only_transport_pinned_commit_and_path(self):
        with patch("github_intake.urllib.request.build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps(RESPONSE).encode()
            self.assertEqual(fetch_task(ORIGIN, TOKEN), TASK)
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.full_url, "https://api.github.com/repos/Wood468/Bookroom/contents/"
                             "bookroom_tasks/synthetic.json?ref=" + ORIGIN["commit"])
            self.assertEqual(request.get_header("Authorization"), "Bearer " + TOKEN)

    def test_source_commit_part_of_bound_digest(self):
        self.assertNotEqual(bound_digest(TASK, ORIGIN), bound_digest(TASK, {**ORIGIN, "commit": "b"*40}))


class Ed25519DelegationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.key = self.root / "authority.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(self.key)],
                       check=True, capture_output=True, timeout=10)
        self.key.chmod(0o600)
        self.der = subprocess.check_output(["openssl", "pkey", "-in", str(self.key), "-pubout",
                                            "-outform", "DER"], timeout=10)
        self.pin = public_fingerprint(self.der)
        self.ticket = issue(TASK, ORIGIN, "worker", self.key, 1000, 2000, nonce="a"*64)
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.store = provision(self.state)
        self.reads, self.calls = [], []
        self.delegation = GitHubDelegation(self.store, self.reader, self.evaluate, self.der, self.pin)

    def reader(self, origin):
        self.reads.append(origin)
        return decode_contents(RESPONSE, origin)

    def evaluate(self, kind, data):
        self.calls.append((kind, data))
        return {"status": "ok"}

    def test_worker_can_verify_after_private_key_removed(self):
        self.key.unlink()  # ephemeral test key only
        result = self.delegation.run(self.ticket, "worker", now_ms=1000)
        self.assertEqual(result["state"], "completed")
        self.assertEqual(self.reads, [ORIGIN])
        self.assertEqual(self.calls, [("benchmark", "example")])
        restarted = GitHubDelegation(provision(self.state), self.reader, self.evaluate, self.der, self.pin)
        with self.assertRaisesRegex(ValueError, "replay"):
            restarted.run(self.ticket, "worker", now_ms=1001)
        self.assertEqual(len(self.calls), 1)

    def test_tampering_and_wrong_worker_stop_before_read(self):
        for mutate in (lambda t: t["approval"]["origin"].update(commit="b"*40),
                       lambda t: t["approval"].update(bound_digest="b"*64),
                       lambda t: t.update(signature="0"*128),
                       lambda t: t["approval"].update(worker="other")):
            ticket = copy.deepcopy(self.ticket)
            mutate(ticket)
            with self.assertRaises(ValueError):
                self.delegation.run(ticket, "worker", now_ms=1000)
        self.assertEqual(self.reads, [])
        self.assertEqual(self.calls, [])

    def test_wrong_authority_fingerprint_rejected(self):
        with self.assertRaises(ValueError):
            verify(self.ticket, "worker", self.der, "0"*64, now_ms=1000)

    def test_expired_ticket_stops_before_read(self):
        with self.assertRaises(ValueError):
            self.delegation.run(self.ticket, "worker", now_ms=2000)
        self.assertEqual(self.reads, [])

    def test_mutated_reader_result_rejected_before_claim(self):
        runner = GitHubDelegation(self.store, lambda _: {**TASK, "input": "altered"},
                                   self.evaluate, self.der, self.pin)
        with self.assertRaisesRegex(ValueError, "approved identity"):
            runner.run(self.ticket, "worker", now_ms=1000)
        self.assertIsNone(self.store.status(TASK["id"]))
        self.assertEqual(self.calls, [])

    def test_wrong_private_key_mode_rejected(self):
        self.key.chmod(0o644)
        with self.assertRaises(ValueError):
            issue(TASK, ORIGIN, "worker", self.key, 1000, 2000)
