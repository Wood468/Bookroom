"""Disposable approvals, atomic consumption and replay across store restarts."""
import copy
import sqlite3
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from approved_delegation import ApprovedLifecycle, issue_approval, verify_approval
from private_state import provision
from offline_lifecycle import task_digest

KEY = b"k" * 32
TASK = {"id": "synthetic", "type": "benchmark", "input": "example"}


class ApprovedDelegationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = provision(self.root)
        self.calls = []
        self.runner = ApprovedLifecycle(self.store, self.evaluate, KEY)

    def evaluate(self, kind, data):
        self.calls.append((kind, data))
        return {"status": "ok"}

    def ticket(self, worker="one", nonce="a"*64, task=TASK):
        return issue_approval(task, worker, KEY, 1000, 2000, nonce=nonce)

    def test_signed_task_completes_and_persistent_replay_rejected(self):
        ticket = self.ticket()
        self.assertEqual(self.runner.run(ticket, TASK, "one", now_ms=1000)["state"], "completed")
        restarted = ApprovedLifecycle(provision(self.root), self.evaluate, KEY)
        with self.assertRaisesRegex(ValueError, "replay"):
            restarted.run(ticket, TASK, "one", now_ms=1100)
        self.assertEqual(len(self.calls), 1)

    def test_wrong_key_worker_task_and_signature_fail_before_claim(self):
        ticket = self.ticket()
        for args in (
            (ticket, TASK, "two", KEY),
            (ticket, {**TASK, "input": "changed"}, "one", KEY),
            (ticket, {**TASK, "id": "different"}, "one", KEY),
            (ticket, TASK, "one", b"z"*32),
            ({**ticket, "signature": "0"*64}, TASK, "one", KEY),
        ):
            with self.subTest(args=args[2]), self.assertRaises(ValueError):
                verify_approval(*args, now_ms=1000)
        self.assertIsNone(self.store.status(TASK["id"]))
        self.assertEqual(self.calls, [])

    def test_expired_future_and_invalid_window_rejected(self):
        ticket = self.ticket()
        for now in (999, 2000):
            with self.assertRaises(ValueError):
                self.runner.run(ticket, TASK, "one", now_ms=now)
        for issued, expires in ((None, 2000), (1000, 301001), (1000, 1000), (True, 2000)):
            with self.assertRaises(ValueError):
                issue_approval(TASK, "one", KEY, issued, expires)
        self.assertIsNone(self.store.status(TASK["id"]))

    def test_actual_process_exit_preserves_consumed_approval(self):
        ticket = self.ticket()
        script = """
import json, os, sys
from approved_delegation import ApprovedLifecycle
from private_state import provision
task, ticket = json.load(sys.stdin)
ApprovedLifecycle(provision(sys.argv[1]), lambda *_: os._exit(77), b'k'*32).run(
    ticket, task, 'one', lease_ms=100, now_ms=1000)
"""
        result = subprocess.run([sys.executable, "-c", script, str(self.root)],
                                input=json.dumps([TASK, ticket]), text=True, timeout=10)
        self.assertEqual(result.returncode, 77)
        reopened = ApprovedLifecycle(provision(self.root), self.evaluate, KEY)
        with self.assertRaisesRegex(ValueError, "replay"):
            reopened.run(ticket, TASK, "one", now_ms=1100)
        self.assertEqual(reopened.run(self.ticket("two", "b"*64), TASK, "two", now_ms=1100)["generation"], 2)

    def test_approval_scope_tampering_rejected(self):
        ticket = self.ticket()
        for field, value in (("audience", "other"), ("nonce", "b"*64), ("expires_ms", 1999),
                             ("version", True), ("worker", "two")):
            changed = copy.deepcopy(ticket)
            changed["approval"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.runner.run(changed, TASK, "one", now_ms=1000)

    def test_approval_nonce_global_replay_even_for_another_signed_task(self):
        self.runner.run(self.ticket(), TASK, "one", now_ms=1000)
        other = {**TASK, "id": "another"}
        with self.assertRaisesRegex(ValueError, "replay"):
            self.runner.run(self.ticket(task=other), other, "one", now_ms=1001)
        self.assertIsNone(self.store.status("another"))

    def test_crash_requires_fresh_approval_for_recovery(self):
        def fail(*_):
            raise RuntimeError("synthetic crash")
        crashed = ApprovedLifecycle(self.store, fail, KEY)
        ticket = self.ticket()
        with self.assertRaises(RuntimeError):
            crashed.run(ticket, TASK, "one", lease_ms=100, now_ms=1000)
        with self.assertRaisesRegex(ValueError, "replay"):
            self.runner.run(ticket, TASK, "one", now_ms=1100)
        fresh = self.ticket("two", "b"*64)
        self.assertEqual(self.runner.run(fresh, TASK, "two", now_ms=1099)["state"], "unavailable")
        self.assertEqual(self.runner.run(fresh, TASK, "two", now_ms=1100)["generation"], 2)
        self.assertEqual(len(self.calls), 1)

    def test_no_unsigned_reclaim_or_silent_upgrade(self):
        def fail(*_):
            raise RuntimeError("synthetic crash")
        with self.assertRaises(RuntimeError):
            ApprovedLifecycle(self.store, fail, KEY).run(self.ticket(), TASK, "one",
                                                         lease_ms=100, now_ms=1000)
        with self.assertRaisesRegex(ValueError, "approval policy"):
            self.store.claim(TASK["id"], "two", 100, now_ms=1100, task_digest=task_digest(TASK))
        unsigned = {**TASK, "id": "unsigned"}
        self.store.claim(unsigned["id"], "one", 100, now_ms=1000, task_digest=task_digest(unsigned))
        with self.assertRaisesRegex(ValueError, "approval policy"):
            self.runner.run(self.ticket("two", "b"*64, unsigned), unsigned, "two", now_ms=1100)

    def test_concurrent_replay_only_one_evaluator(self):
        ticket = self.ticket()
        barrier = threading.Barrier(2)
        results = []
        def attempt():
            try:
                worker = ApprovedLifecycle(provision(self.root), self.evaluate, KEY)
                barrier.wait(timeout=5)
                results.append(worker.run(ticket, TASK, "one", now_ms=1000)["state"])
            except ValueError as exc:
                results.append("replay" if "replay" in str(exc) else "unexpected")
        threads = [threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertFalse(any(t.is_alive() for t in threads))
        self.assertCountEqual(results, ["completed", "replay"])
        self.assertEqual(len(self.calls), 1)

    def test_failed_nonce_write_rolls_back_claim_and_binding(self):
        with sqlite3.connect(self.store.filename) as db:
            db.execute("""CREATE TRIGGER fail_nonce BEFORE INSERT ON approval_nonces
                BEGIN SELECT RAISE(ABORT,'synthetic failpoint'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.runner.run(self.ticket(), TASK, "one", now_ms=1000)
        self.assertIsNone(self.store.status(TASK["id"]))
        with sqlite3.connect(self.store.filename) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM task_bindings").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM approval_nonces").fetchone()[0], 0)
            db.execute("DROP TRIGGER fail_nonce")
        self.assertEqual(self.runner.run(self.ticket(), TASK, "one", now_ms=1000)["state"], "completed")
