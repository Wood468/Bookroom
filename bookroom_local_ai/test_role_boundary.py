"""Disposable role checks and asymmetric signed-task encrypted recovery."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from approval_authority import issue
from disposable_credentials import provision as provision_credentials
from durable_claims import ClaimStore
from encrypted_state import create, recover
from github_delegation import GitHubDelegation
from github_intake import blob_hash, REPO
from private_state import provision
from restricted_worker import run_once
from role_boundary import uid_plan, verify_role
from state_backup import checkpoint


class RoleBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.info = provision_credentials(cls.root, disposable_verified=True)
        cls.roles = cls.root / "bookroom-disposable-credentials"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def plan(self, role):
        # Only role ownership validation is exercised here, not OS credential
        # isolation. Each test runs as the same ordinary development UID.
        uid = os.geteuid()
        other = iter(n for n in range(10001, 10010) if n != uid)
        return {name: uid if name == role else next(other) for name in ("authority", "worker", "recovery", "evidence")}

    def test_reject_same_uid_root_bool_and_missing_role(self):
        for val in ({"authority": 1, "worker": 1, "recovery": 2, "evidence": 3},
                    {"authority": 0, "worker": 1, "recovery": 2, "evidence": 3},
                    {"authority": True, "worker": 1, "recovery": 2, "evidence": 3},
                    {"authority": 1, "worker": 2, "recovery": 3}):
            with self.assertRaises(ValueError):
                uid_plan(val)

    @unittest.skipIf(os.geteuid() == 0, "requires ordinary non-root test user")
    def test_worker_role_has_only_expected_files_and_pinned_public_material(self):
        result = verify_role(self.roles / "worker", "worker", self.plan("worker"),
                             authority_pin=self.info["authority_sha256"], recipient_pin=self.info["recipient_sha256"])
        self.assertNotIn("approval.pem", result["credential_files"])
        self.assertNotIn("recipient.pem", result["credential_files"])
        self.assertFalse(result["production_startup_authorized"])

    @unittest.skipIf(os.geteuid() == 0, "requires ordinary non-root test user")
    def test_wrong_uid_or_pin_rejected(self):
        for plan, pin in ((self.plan("authority"), self.info["authority_sha256"]),
                          (self.plan("worker"), "0"*64)):
            with self.assertRaises(ValueError):
                verify_role(self.roles / "worker", "worker", plan,
                            authority_pin=pin, recipient_pin=self.info["recipient_sha256"])

    @unittest.skipIf(os.geteuid() == 0, "requires ordinary non-root test user")
    def test_private_authority_file_in_worker_mount_rejected(self):
        path = self.roles / "worker" / "approval.pem"
        path.write_bytes(b"unexpected")
        try:
            path.chmod(0o600)
            with self.assertRaises(ValueError):
                verify_role(self.roles / "worker", "worker", self.plan("worker"),
                            authority_pin=self.info["authority_sha256"], recipient_pin=self.info["recipient_sha256"])
        finally:
            path.unlink()

    def test_full_asymmetric_approval_recovery_and_replay(self):
        # Real Ed25519 issue/verify, signed immutable Git blob, actual bounded
        # worker process, encrypted backup, independent recheck and replay refusal.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task = {"id": "role-recovery", "type": "benchmark", "input": "fixture only"}
            raw = json.dumps(task).encode()
            origin = {"repo": REPO, "commit": "a"*40, "blob": blob_hash(raw),
                      "path": "bookroom_tasks/role-recovery.json"}
            now = int(time.time()*1000)
            ticket = issue(task, origin, "worker", self.roles/"authority"/"approval.pem", now-100, now+120000)
            for name, data in (("ticket.json", json.dumps(ticket).encode()), ("fixture.json", raw)):
                path = root/name
                path.write_bytes(data)
                path.chmod(0o600)
            state = root/"state"
            state.mkdir(mode=0o700)
            der = self.roles/"worker"/"approval.der"
            pin = self.info["authority_sha256"]
            outcome = run_once(ticket_file=root/"ticket.json", fixture_file=root/"fixture.json",
                               authority_der_file=der, authority_fingerprint=pin,
                               private_state_parent=state, worker="worker", disposable_verified=True, now_ms=now)
            self.assertEqual(outcome["state"], "completed")
            store = provision(state)
            encrypted = root/"bookroom-offline-role.cms"
            recipient = self.roles/"worker"/"recipient.crt"
            recipient_pin = self.info["recipient_sha256"]
            manifest, manifest_pin = create(store.filename, encrypted, recipient, recipient_pin)
            latest = checkpoint(store.filename)["state_sha256"]
            recovered = root/"bookroom-offline-recovered-role.sqlite3"
            evidence = recover(encrypted, manifest, expected_manifest_sha256=manifest_pin,
                               expected_latest_state_sha256=latest, cert=self.roles/"recovery"/"recipient.crt",
                               expected_cert_sha256=recipient_pin, recovery_key=self.roles/"recovery"/"recipient.pem",
                               destination=recovered)
            self.assertEqual(evidence["state_sha256"], latest)
            reader = lambda _: task
            delegated = GitHubDelegation(ClaimStore(recovered), reader,
                                        lambda *_: self.fail("replayed"), der.read_bytes(), pin)
            with self.assertRaisesRegex(ValueError, "replay"):
                delegated.run(ticket, "worker", now_ms=now+1)
