"""Disposable integrated approval -> immutable fixture intake -> real HTTP relay
-> fenced SQLite completion -> verified backup. No real GitHub or Ollama call.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import upstream_worker
from approval_authority import issue, public_fingerprint
from github_delegation import GitHubDelegation
from github_intake import decode_contents
from gateway import TASKS, validate_output
from model_config import inference_payload
from private_state import provision
from state_backup import backup, verify_backup, checkpoint
import test_relay_integration
from test_github_delegation import TASK, ORIGIN, RESPONSE


class DelegationEndToEnd(unittest.TestCase):
    setUpClass = classmethod(test_relay_integration.LoopbackRelayIntegration.setUpClass.__func__)
    tearDownClass = classmethod(test_relay_integration.LoopbackRelayIntegration.tearDownClass.__func__)

    def test_approved_task_http_inference_persisted_and_backed_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / "authority.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private)],
                           check=True, capture_output=True, timeout=10)
            private.chmod(0o600)
            public = subprocess.check_output(["openssl", "pkey", "-in", str(private),
                                              "-pubout", "-outform", "DER"], timeout=10)
            ticket = issue(TASK, ORIGIN, "worker", private, 1000, 2000)
            private.unlink()
            store = provision(root)
            calls = []
            def evaluate(kind, data):
                calls.append(kind)
                result = upstream_worker.fetch(inference_payload(kind, data, TASKS))
                output = validate_output(kind, json.loads(result["message"]["content"]))
                return output
            reader = lambda origin: decode_contents(RESPONSE, origin)
            api = GitHubDelegation(store, reader, evaluate, public, public_fingerprint(public))
            with patch.object(upstream_worker, "OLLAMA_URL", "http://127.0.0.1:%d/api/chat" % self.relay.server_port), \
                    patch.dict(os.environ, {"BOOKROOM_RELAY_TOKEN": "a"*64}):
                self.assertEqual(api.run(ticket, "worker", now_ms=1000)["state"], "completed")
                with self.assertRaisesRegex(ValueError, "replay"):
                    api.run(ticket, "worker", now_ms=1001)
            self.assertEqual(calls, ["benchmark"])
            self.assertEqual(json.loads(store.status(TASK["id"])["result"]), {"status": "ok"})
            path = root / "bookroom-offline-e2e.sqlite3"
            manifest, pin = backup(store.filename, path)
            self.assertEqual(manifest["counts"]["approval_nonces"], 1)
            self.assertTrue(verify_backup(path, manifest, pin, checkpoint(store.filename)["state_sha256"]))
