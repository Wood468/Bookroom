"""Crash/restart, lease and fencing regression for offline durable claims."""
import tempfile
import threading
import unittest
from pathlib import Path
from durable_claims import ClaimStore


class DurableClaimTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "claims.db"
        self.store = ClaimStore(self.path)

    def test_restart_and_expiry_recovery(self):
        self.assertEqual(self.store.claim("task", "old", 100, now_ms=1000), 1)
        recovered = ClaimStore(self.path)
        self.assertIsNone(recovered.claim("task", "new", 100, now_ms=1099))
        self.assertEqual(recovered.claim("task", "new", 100, now_ms=1100), 2)
        self.assertFalse(self.store.complete("task", "old", 1, "stale", now_ms=1101))
        self.assertTrue(recovered.complete("task", "new", 2, "ok", now_ms=1101))
        self.assertIsNone(self.store.claim("task", "third", 100, now_ms=9999))
        self.assertEqual(self.store.status("task")["result"], "ok")

    def test_renew_requires_current_unexpired_generation(self):
        self.assertEqual(self.store.claim("task", "one", 100, now_ms=100), 1)
        self.assertFalse(self.store.renew("task", "other", 1, 100, now_ms=110))
        self.assertTrue(self.store.renew("task", "one", 1, 100, now_ms=110))
        self.assertFalse(self.store.renew("task", "one", 1, 100, now_ms=211))
        self.assertEqual(self.store.claim("task", "two", 100, now_ms=211), 2)
        self.assertFalse(self.store.renew("task", "one", 1, 100, now_ms=212))

    def test_concurrent_claim_only_one_wins(self):
        barrier = threading.Barrier(8)
        results = []
        lock = threading.Lock()
        def compete(index):
            barrier.wait()
            value = ClaimStore(self.path).claim("task", str(index), 1000, now_ms=100)
            with lock:
                results.append(value)
        threads = [threading.Thread(target=compete, args=(i,)) for i in range(8)]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=10)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(results.count(1), 1)
        self.assertEqual(results.count(None), 7)

    def test_invalid_inputs_fail_closed(self):
        for lease in (0, -1, True, 3600001):
            with self.subTest(lease=lease), self.assertRaises(ValueError):
                self.store.claim("task", "owner", lease, now_ms=100)
        with self.assertRaises(ValueError):
            self.store.claim("", "owner", 100)
        with self.assertRaises(ValueError):
            self.store.complete("task", "owner", 1, "x" * 65537)


if __name__ == "__main__":
    unittest.main()
