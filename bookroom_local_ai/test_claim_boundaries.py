"""Boundary regressions for durable worker ownership and clock validation."""
import tempfile
import unittest
from pathlib import Path
from durable_claims import ClaimStore


class ClaimBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ClaimStore(Path(self.tmp.name) / 'claims.db')

    def test_all_operations_reject_invalid_clocks(self):
        for now in (-1, True, 1.5, '100', 9223372036854775808):
            with self.subTest(now=now):
                with self.assertRaises(ValueError):
                    self.store.claim('task', 'worker', 100, now_ms=now)
                with self.assertRaises(ValueError):
                    self.store.renew('task', 'worker', 1, 100, now_ms=now)
                with self.assertRaises(ValueError):
                    self.store.complete('task', 'worker', 1, '{}', now_ms=now)

    def test_control_characters_rejected(self):
        for task, owner in [('task\nspoof', 'worker'), ('task', 'worker\rspoof'),
                            ('task\x00', 'worker'), ('task', '\tworker')]:
            with self.subTest(task=repr(task), owner=repr(owner)):
                with self.assertRaises(ValueError):
                    self.store.claim(task, owner, 100, now_ms=100)

    def test_expired_claim_cannot_complete_or_renew(self):
        self.assertEqual(self.store.claim('task', 'worker', 10, now_ms=100), 1)
        self.assertFalse(self.store.renew('task', 'worker', 1, 10, now_ms=110))
        self.assertFalse(self.store.complete('task', 'worker', 1, '{}', now_ms=110))
        self.assertEqual(self.store.claim('task', 'replacement', 10, now_ms=110), 2)
        self.assertFalse(self.store.complete('task', 'worker', 1, '{}', now_ms=111))


if __name__ == '__main__':
    unittest.main()
