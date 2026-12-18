"""Real disposable SQLite online backup; no restore and no production data."""
import copy
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from approved_delegation import issue_approval, ApprovedLifecycle
from github_intake import canonical
from private_state import provision
from state_backup import backup, checkpoint, verify_backup

TASK = {"id": "test", "type": "benchmark", "input": "disposable"}
KEY = b"b"*32


class StateBackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = provision(self.root)
        self.path = self.root / "bookroom-offline-one.sqlite3"

    def complete(self, task, nonce):
        ticket = issue_approval(task, "worker", KEY, 1000, 2000, nonce=nonce)
        ApprovedLifecycle(self.store, lambda *_: {"status": "ok"}, KEY).run(
            ticket, task, "worker", now_ms=1000)

    def test_backup_contains_replay_ledger_and_matches_snapshot(self):
        self.complete(TASK, "a"*64)
        manifest, pin = backup(self.store.filename, self.path)
        state = checkpoint(self.store.filename)
        self.assertEqual(manifest["counts"]["approval_nonces"], 1)
        self.assertEqual(manifest["state_sha256"], state["state_sha256"])
        self.assertTrue(verify_backup(self.path, manifest, pin, state["state_sha256"]))

    def test_stale_backup_rejected_after_new_approval(self):
        self.complete(TASK, "a"*64)
        manifest, pin = backup(self.store.filename, self.path)
        self.complete({**TASK, "id": "next"}, "b"*64)
        current = checkpoint(self.store.filename)
        with self.assertRaisesRegex(ValueError, "rollback"):
            verify_backup(self.path, manifest, pin, current["state_sha256"])

    def test_manifest_and_database_tampering_rejected(self):
        manifest, pin = backup(self.store.filename, self.path)
        changed = copy.deepcopy(manifest)
        changed["counts"]["claims"] = 100
        with self.assertRaises(ValueError):
            verify_backup(self.path, changed, pin, manifest["state_sha256"])
        with self.path.open("ab") as out:
            out.write(b"tamper")
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            verify_backup(self.path, manifest, pin, manifest["state_sha256"])

    def test_non_overwriting_backup_and_unsafe_sidecar(self):
        self.path.write_bytes(b"untouched")
        with self.assertRaises(FileExistsError):
            backup(self.store.filename, self.path)
        self.assertEqual(self.path.read_bytes(), b"untouched")
        other = self.root / "bookroom-offline-two.sqlite3"
        Path(str(other) + "-wal").touch()
        with self.assertRaises(ValueError):
            backup(self.store.filename, other)
        self.assertFalse(other.exists())

    def test_backup_symlink_rejected(self):
        target = self.root / "target"
        target.write_bytes(b"untouched")
        self.path.symlink_to(target)
        with self.assertRaises((ValueError, OSError)):
            backup(self.store.filename, self.path)
        self.assertEqual(target.read_bytes(), b"untouched")
