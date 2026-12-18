"""Real OpenSSL encrypted disposable state recovery; no production keys or data."""
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path

from approved_delegation import issue_approval, ApprovedLifecycle
from disposable_credentials import provision as provision_credentials
from encrypted_state import create, recover, sha
from github_intake import canonical
from private_state import provision
from durable_claims import ClaimStore
from state_backup import checkpoint

TASK = {"id": "synthetic-recovery", "type": "benchmark", "input": "synthetic data"}
KEY = b"k"*32


class EncryptedStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = tempfile.TemporaryDirectory()
        cls.key_root = Path(cls.keys.name)
        info = provision_credentials(cls.key_root, disposable_verified=True)
        cls.root = cls.key_root / "bookroom-disposable-credentials"
        cls.cert = cls.root / "worker" / "recipient.crt"
        cls.key = cls.root / "recovery" / "recipient.pem"
        cls.pin = info["recipient_sha256"]

    @classmethod
    def tearDownClass(cls):
        cls.keys.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.store = provision(self.home)
        self.path = self.home / "bookroom-offline-test.cms"
        self.destination = self.home / "bookroom-offline-recovered-test.sqlite3"
        self.ticket = issue_approval(TASK, "worker", KEY, 1000, 2000, nonce="a"*64)
        self.lifecycle = ApprovedLifecycle(self.store, lambda *_: {"status": "ok"}, KEY)
        self.lifecycle.run(self.ticket, TASK, "worker", now_ms=1000)
        self.manifest, self.manifest_pin = create(self.store.filename, self.path, self.cert, self.pin)

    def recover(self, **kwargs):
        args = {"expected_manifest_sha256": self.manifest_pin,
                "expected_latest_state_sha256": self.manifest["state_sha256"],
                "cert": self.cert, "expected_cert_sha256": self.pin,
                "recovery_key": self.key, "destination": self.destination}
        args.update(kwargs)
        return recover(self.path, self.manifest, **args)

    def test_encrypted_round_trip_preserves_replay_ledger(self):
        self.assertNotIn(b"synthetic-recovery", self.path.read_bytes())
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        result = self.recover()
        self.assertFalse(result["production_restore_authorized"])
        self.assertEqual(result["counts"]["approval_nonces"], 1)
        self.assertEqual(checkpoint(self.destination), checkpoint(self.store.filename))
        self.assertEqual(stat.S_IMODE(self.destination.stat().st_mode), 0o600)
        with sqlite3.connect(self.destination) as db:
            self.assertEqual(db.execute("SELECT nonce FROM approval_nonces").fetchone()[0], "a"*64)
        restored = ApprovedLifecycle(ClaimStore(self.destination), lambda *_: self.fail("replayed"), KEY)
        with self.assertRaisesRegex(ValueError, "replay"):
            restored.run(self.ticket, TASK, "worker", now_ms=1001)

    def test_stale_and_wrong_manifest_pins_refused(self):
        for overrides in ({"expected_latest_state_sha256":"0"*64},
                          {"expected_manifest_sha256":"0"*64},
                          {"expected_cert_sha256":"0"*64}):
            with self.assertRaises(ValueError):
                self.recover(**overrides)
            self.assertFalse(self.destination.exists())

    def test_ciphertext_tamper_rejected(self):
        raw = bytearray(self.path.read_bytes())
        raw[-1] ^= 1
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            self.recover()
        self.assertFalse(self.destination.exists())

    def test_gcm_authentication_rejects_rehashed_corruption(self):
        raw = bytearray(self.path.read_bytes())
        raw[len(raw)//2] ^= 1
        self.path.write_bytes(raw)
        self.manifest["ciphertext_sha256"] = sha(raw)
        self.manifest_pin = sha(canonical(self.manifest))
        with self.assertRaisesRegex(ValueError, "authenticated CMS operation failed"):
            self.recover()
        self.assertFalse(self.destination.exists())

    def test_wrong_recovery_key_fails_without_candidate(self):
        wrong = self.root / "authority" / "approval.pem"
        with self.assertRaisesRegex(ValueError, "authenticated CMS operation failed"):
            self.recover(recovery_key=wrong)
        self.assertFalse(self.destination.exists())

    def test_no_overwrite_existing_backup_or_recovery_candidate(self):
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            create(self.store.filename, self.path, self.cert, self.pin)
        self.assertEqual(self.path.read_bytes(), before)
        self.destination.write_bytes(b"untouched")
        with self.assertRaises(ValueError):
            self.recover()
        self.assertEqual(self.destination.read_bytes(), b"untouched")

    def test_newer_approval_state_prevents_old_snapshot_recovery(self):
        other = {**TASK, "id": "more-recent"}
        ticket = issue_approval(other, "worker", KEY, 1000, 2000, nonce="b"*64)
        self.lifecycle.run(ticket, other, "worker", now_ms=1001)
        with self.assertRaisesRegex(ValueError, "rollback"):
            self.recover(expected_latest_state_sha256=checkpoint(self.store.filename)["state_sha256"])
        self.assertFalse(self.destination.exists())

    def test_recovered_candidate_not_placed_in_live_claims_path(self):
        with self.assertRaises(ValueError):
            self.recover(destination=Path(self.store.filename))

    def test_provisioned_credentials_separate_and_exclusive(self):
        self.assertFalse((self.root / "worker" / "approval.pem").exists())
        self.assertFalse((self.root / "worker" / "recipient.pem").exists())
        tokens = [(self.root / "worker" / n).read_bytes() for n in ("gateway.token", "relay.token")]
        tokens.append((self.root / "evidence" / "evidence.key").read_bytes())
        self.assertEqual(len(set(tokens)), 3)
        self.assertTrue(all(len(t) == 64 for t in tokens))
        for p in self.root.rglob("*"):
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o700 if p.is_dir() else 0o600)
        with self.assertRaises(FileExistsError):
            provision_credentials(self.key_root, disposable_verified=True)
        with self.assertRaises(ValueError):
            provision_credentials(self.home, disposable_verified=False)

    def test_wal_source_snapshot_includes_committed_state(self):
        with sqlite3.connect(self.store.filename) as db:
            db.execute("PRAGMA journal_mode=WAL")
        other = {**TASK, "id": "wal-committed"}
        ticket = issue_approval(other, "worker", KEY, 1000, 2000, nonce="c"*64)
        self.lifecycle.run(ticket, other, "worker", now_ms=1000)
        self.path = self.home / "bookroom-offline-wal.cms"
        self.manifest, self.manifest_pin = create(self.store.filename, self.path, self.cert, self.pin)
        self.assertEqual(self.recover()["counts"]["approval_nonces"], 2)
