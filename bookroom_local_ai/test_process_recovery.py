"""Actual process exit and cross-connection timing, disposable SQLite only."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from durable_claims import ClaimStore
from offline_lifecycle import OfflineLifecycle, task_digest


class ProcessRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'claims.db'
        self.task = {'id': 'crash', 'type': 'benchmark', 'input': 'synthetic'}

    def test_abrupt_worker_exit_then_recovery_then_completed_restart(self):
        code = """
import os, sys
from durable_claims import ClaimStore
from offline_lifecycle import OfflineLifecycle
task = {'id':'crash','type':'benchmark','input':'synthetic'}
OfflineLifecycle(ClaimStore(sys.argv[1]), lambda *_: os._exit(73)).run(
    task, 'crashed', lease_ms=100, now_ms=1000)
"""
        result = subprocess.run([sys.executable, '-c', code, str(self.path)], timeout=10)
        self.assertEqual(result.returncode, 73)
        store = ClaimStore(self.path)
        self.assertEqual(store.status('crash')['owner'], 'crashed')
        lifecycle = OfflineLifecycle(store, lambda *_: {'status': 'ok'})
        self.assertEqual(lifecycle.run(self.task, 'new', now_ms=1099)['state'], 'unavailable')
        self.assertEqual(lifecycle.run(self.task, 'new', now_ms=1100)['generation'], 2)
        self.assertFalse(store.complete('crash', 'crashed', 1, '{}', now_ms=1101))
        self.assertEqual(json.loads(ClaimStore(self.path).status('crash')['result']), {'status': 'ok'})
        self.assertEqual(OfflineLifecycle(ClaimStore(self.path), lambda *_: self.fail('replayed')).run(
            self.task, 'third', now_ms=99999)['state'], 'unavailable')

    def test_clock_sample_occurs_after_write_lock(self):
        store = ClaimStore(self.path)
        store.claim('crash', 'old', 100, now_ms=1000, task_digest=task_digest(self.task))
        blocker = sqlite3.connect(self.path, isolation_level=None)
        blocker.execute('BEGIN IMMEDIATE')
        entered = threading.Event()
        called = threading.Event()
        result = []
        original = store._connect
        def connect():
            db = original()
            entered.set()
            return db
        def clock(_):
            called.set()
            return 1100
        try:
            with patch.object(store, '_connect', side_effect=connect), patch.object(store, '_clock', side_effect=clock):
                worker = threading.Thread(target=lambda: result.append(store.complete('crash', 'old', 1, '{}')))
                worker.start()
                self.assertTrue(entered.wait(2))
                self.assertFalse(called.wait(.1))
                blocker.rollback()
                worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result, [False])
                self.assertTrue(called.is_set())
        finally:
            blocker.close()
