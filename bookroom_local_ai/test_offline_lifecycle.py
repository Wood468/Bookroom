"""Offline lifecycle tests; no network, subprocess, Docker or production."""
import unittest
from offline_lifecycle import OfflineLifecycle


class FakeStore:
    def __init__(self):
        self.generation = 0
        self.claimed = False
        self.result = None

    def claim(self, task_id, owner, lease_ms, now_ms=None, task_digest=None):
        if self.claimed:
            return None
        self.claimed = True
        self.generation += 1
        return self.generation

    def complete(self, task_id, owner, generation, result, now_ms=None):
        if generation != self.generation:
            return False
        self.result = result
        return True


class OfflineLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        self.calls = []
        self.lifecycle = OfflineLifecycle(self.store, lambda kind, data: self.calls.append((kind, data)) or {'status': 'ok'})
        self.task = {'id': 't1', 'type': 'benchmark', 'input': 'synthetic'}

    def test_completion_and_no_reexecution(self):
        self.assertEqual(self.lifecycle.run(self.task, 'worker', now_ms=100)['state'], 'completed')
        self.assertEqual(self.lifecycle.run(self.task, 'worker', now_ms=101)['state'], 'unavailable')
        self.assertEqual(self.calls, [('benchmark', 'synthetic')])
        self.assertEqual(self.store.result, '{"status":"ok"}')

    def test_invalid_task_never_claimed(self):
        for task in ({'id':'x','type':'shell','input':'rm'}, {'id':'x','type':'benchmark','input':'ok','command':'sh'}, {'id':'x','type':'benchmark','input':None}):
            with self.subTest(task=task), self.assertRaises(ValueError):
                self.lifecycle.run(task, 'worker')
        self.assertEqual(self.store.generation, 0)

    def test_failed_evaluation_leaves_claim_for_recovery(self):
        def fail(*args):
            raise RuntimeError('synthetic crash')
        with self.assertRaises(RuntimeError):
            OfflineLifecycle(self.store, fail).run(self.task, 'worker')
        self.assertTrue(self.store.claimed)
        self.assertIsNone(self.store.result)

    def test_stale_generation_does_not_commit(self):
        def replace(*args):
            self.store.generation += 1
            return {'status':'ok'}
        result = OfflineLifecycle(self.store, replace).run(self.task, 'old')
        self.assertEqual(result['state'], 'stale')
        self.assertIsNone(self.store.result)

    def test_nonfinite_and_oversized_results_rejected(self):
        for result in ({'value':float('nan')}, {'value':'x'*65537}):
            with self.subTest(result_type=type(result)), self.assertRaises(ValueError):
                OfflineLifecycle(FakeStore(), lambda *_: result).run(self.task, 'worker')


if __name__ == '__main__':
    unittest.main()
