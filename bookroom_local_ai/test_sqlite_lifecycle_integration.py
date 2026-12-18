"""Integration of restricted offline lifecycle with real SQLite recovery.

Uses only a disposable temporary database and synthetic evaluator.
"""
import json
import tempfile
import unittest
from pathlib import Path

from durable_claims import ClaimStore
from offline_lifecycle import OfflineLifecycle, task_digest


class SQLiteLifecycleIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'tasks.db'
        self.task = {'id': 'synthetic-1', 'type': 'benchmark', 'input': 'synthetic'}

    def test_completed_task_survives_process_style_restart(self):
        first = OfflineLifecycle(ClaimStore(self.path), lambda *_: {'status': 'ok'})
        self.assertEqual(first.run(self.task, 'worker-a', now_ms=1000)['state'], 'completed')
        restarted = OfflineLifecycle(ClaimStore(self.path), lambda *_: self.fail('must not run twice'))
        self.assertEqual(restarted.run(self.task, 'worker-b', now_ms=2000)['state'], 'unavailable')
        self.assertEqual(json.loads(ClaimStore(self.path).status('synthetic-1')['result']), {'status': 'ok'})

    def test_crashed_worker_recovered_only_after_expiry(self):
        def crash(*_):
            raise RuntimeError('simulated crash')
        with self.assertRaises(RuntimeError):
            OfflineLifecycle(ClaimStore(self.path), crash).run(self.task, 'crashed', lease_ms=100, now_ms=1000)
        resumed = OfflineLifecycle(ClaimStore(self.path), lambda *_: {'status': 'recovered'})
        self.assertEqual(resumed.run(self.task, 'replacement', lease_ms=100, now_ms=1099)['state'], 'unavailable')
        self.assertEqual(resumed.run(self.task, 'replacement', lease_ms=100, now_ms=1100)['state'], 'completed')
        record = ClaimStore(self.path).status('synthetic-1')
        self.assertEqual(record['generation'], 2)
        self.assertEqual(json.loads(record['result']), {'status': 'recovered'})

    def test_replaced_worker_cannot_commit_stale_result(self):
        def take_over(*_):
            other = ClaimStore(self.path)
            self.assertEqual(other.claim('synthetic-1', 'replacement', 100, now_ms=1100,
                                         task_digest=task_digest(self.task)), 2)
            return {'status': 'stale'}
        original = OfflineLifecycle(ClaimStore(self.path), take_over)
        self.assertEqual(original.run(self.task, 'original', lease_ms=100, now_ms=1000)['state'], 'stale')
        record = ClaimStore(self.path).status('synthetic-1')
        self.assertEqual(record['owner'], 'replacement')
        self.assertIsNone(record['result'])


if __name__ == '__main__':
    unittest.main()
