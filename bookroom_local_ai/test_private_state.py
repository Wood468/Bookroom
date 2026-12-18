"""Real disposable filesystem and SQLite provisioning tests."""
import os
import stat
import tempfile
import unittest
from pathlib import Path

from private_state import provision, STATE_NAME, DB_NAME


class PrivateStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root / STATE_NAME
        self.db = self.state / DB_NAME

    def test_private_state_persisted_and_reopened(self):
        store = provision(self.root)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.db.stat().st_mode), 0o600)
        self.assertEqual(store.claim("task", "worker", 100, now_ms=1), 1)
        self.assertTrue(store.complete("task", "worker", 1, "ok", now_ms=2))
        self.assertEqual(provision(self.root).status("task")["result"], "ok")

    def test_wrong_parent_mode_refuses_without_repair(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            provision(self.root)
        self.assertFalse(self.state.exists())
        self.assertEqual(stat.S_IMODE(self.root.stat().st_mode), 0o755)

    def test_wrong_directory_mode_refuses_without_repair(self):
        self.state.mkdir(mode=0o755)
        with self.assertRaises(ValueError):
            provision(self.root)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o755)

    def test_symlink_directory_not_followed(self):
        target = self.root / "target"
        target.mkdir(mode=0o700)
        self.state.symlink_to(target, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            provision(self.root)
        self.assertEqual(list(target.iterdir()), [])

    def test_database_symlink_not_followed(self):
        self.state.mkdir(mode=0o700)
        target = self.root / "target"
        target.write_text("untouched")
        target.chmod(0o600)
        self.db.symlink_to(target)
        with self.assertRaises((ValueError, OSError)):
            provision(self.root)
        self.assertEqual(target.read_text(), "untouched")

    def test_hardlink_database_rejected(self):
        self.state.mkdir(mode=0o700)
        target = self.root / "other"
        target.write_text("untouched")
        target.chmod(0o600)
        os.link(target, self.db)
        with self.assertRaises(ValueError):
            provision(self.root)
        self.assertEqual(target.read_text(), "untouched")

    def test_insecure_db_and_unexpected_sidecars_rejected(self):
        provision(self.root)
        self.db.chmod(0o644)
        with self.assertRaises(ValueError):
            provision(self.root)
        self.db.chmod(0o600)
        (self.state / "unexpected").write_text("untouched")
        with self.assertRaises(ValueError):
            provision(self.root)

    def test_sidecar_without_db_rejected(self):
        self.state.mkdir(mode=0o700)
        (self.state / (DB_NAME + "-journal")).touch(mode=0o600)
        with self.assertRaises(ValueError):
            provision(self.root)
        self.assertFalse(self.db.exists())
