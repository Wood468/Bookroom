"""Offline task identity binding, atomic race and legacy migration acceptance."""
import tempfile
import threading
import unittest
from pathlib import Path
from durable_claims import ClaimStore
from offline_lifecycle import OfflineLifecycle, task_digest


class IdentityBindingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "claims.db"
        self.store = ClaimStore(self.path)
        self.a = {"id": "same", "type": "benchmark", "input": "alpha"}
        self.b = {"id": "same", "type": "benchmark", "input": "beta"}

    def test_changed_payload_rejected_during_and_after_lease(self):
        self.assertEqual(self.store.claim("same", "one", 100, now_ms=1000,
                                          task_digest=task_digest(self.a)), 1)
        for now in (1050, 1100):
            with self.subTest(now=now), self.assertRaisesRegex(ValueError, "identity"):
                self.store.claim("same", "two", 100, now_ms=now,
                                 task_digest=task_digest(self.b))
        self.assertEqual(ClaimStore(self.path).claim("same", "two", 100, now_ms=1100,
                                                    task_digest=task_digest(self.a)), 2)

    def test_lifecycle_rejects_id_reuse_with_changed_payload(self):
        lifecycle = OfflineLifecycle(self.store, lambda *_: {"status": "ok"})
        self.assertEqual(lifecycle.run(self.a, "one", now_ms=1000)["state"], "completed")
        with self.assertRaisesRegex(ValueError, "identity"):
            lifecycle.run(self.b, "two", now_ms=2000)

    def test_legacy_unbound_id_fails_closed(self):
        self.assertEqual(self.store.claim("same", "legacy", 100, now_ms=1000), 1)
        with self.assertRaisesRegex(ValueError, "legacy"):
            ClaimStore(self.path).claim("same", "new", 100, now_ms=1100,
                                        task_digest=task_digest(self.a))

    def test_atomic_first_claim_binds_single_payload(self):
        barrier = threading.Barrier(2)
        results = []
        lock = threading.Lock()
        def attempt(task, owner):
            barrier.wait()
            try:
                value = ClaimStore(self.path).claim("same", owner, 100, now_ms=1000,
                                                    task_digest=task_digest(task))
            except ValueError:
                value = "rejected"
            with lock:
                results.append(value)
        threads = [threading.Thread(target=attempt, args=(task, str(i)))
                   for i, task in enumerate((self.a, self.b))]
        for thread in threads: thread.start()
        for thread in threads: thread.join(timeout=10)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertCountEqual(results, [1, "rejected"])

    def test_hash_is_canonical_and_excludes_task_id(self):
        self.assertEqual(task_digest(self.a),
                         task_digest({"input": "alpha", "type": "benchmark", "id": "other"}))
        self.assertNotEqual(task_digest(self.a), task_digest(self.b))


if __name__ == "__main__":
    unittest.main()
