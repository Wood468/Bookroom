"""Offline durable task claims for a future single-host worker.

No task execution, network calls, GitHub writes, or production integration.
SQLite provides atomic compare-and-swap ownership and crash-safe expiry.
"""
import sqlite3
from contextlib import closing
import re
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    task_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    generation INTEGER NOT NULL CHECK (generation > 0),
    deadline_ms INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('claimed','completed')),
    result TEXT
);
"""


class ClaimStore:
    def __init__(self, filename):
        self.filename = str(Path(filename))
        with closing(self._connect()) as db, db:
            db.executescript(SCHEMA)
            db.execute("""CREATE TABLE IF NOT EXISTS task_bindings (
                task_id TEXT PRIMARY KEY, digest TEXT NOT NULL
                CHECK (length(digest)=64),
                FOREIGN KEY(task_id) REFERENCES claims(task_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS approval_nonces (
                nonce TEXT PRIMARY KEY, task_id TEXT NOT NULL,
                digest TEXT NOT NULL, owner TEXT NOT NULL, consumed_ms INTEGER NOT NULL,
                FOREIGN KEY(task_id) REFERENCES claims(task_id))""")
            db.execute("CREATE INDEX IF NOT EXISTS approval_task_lookup ON approval_nonces(task_id)")

    def _connect(self):
        db = sqlite3.connect(self.filename, timeout=5, isolation_level=None)
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def _validate(task_id, owner):
        if not isinstance(task_id, str) or not 0 < len(task_id) <= 128 or any(ord(c) < 32 for c in task_id):
            raise ValueError("invalid task ID")
        if not isinstance(owner, str) or not 0 < len(owner) <= 128 or any(ord(c) < 32 for c in owner):
            raise ValueError("invalid owner")

    def claim(self, task_id, owner, lease_ms, now_ms=None, task_digest=None,
              *, approval=None):
        """Trusted internal primitive; approval fields must already be authenticated.

        A successful approved claim and nonce consumption commit atomically.
        The low-level unapproved claim API remains for offline tests only.
        """
        self._validate(task_id, owner)
        if not isinstance(lease_ms, int) or isinstance(lease_ms, bool) or not 1 <= lease_ms <= 3600000:
            raise ValueError("invalid lease")
        if task_digest is not None and (not isinstance(task_digest, str) or
                re.fullmatch(r"[0-9a-f]{64}", task_digest) is None):
            raise ValueError("invalid task digest")
        if approval is not None:
            if (not isinstance(approval, tuple) or len(approval) != 3 or task_digest is None
                    or not isinstance(approval[0], str)
                    or re.fullmatch(r"[0-9a-f]{64}", approval[0]) is None):
                raise ValueError("invalid verified approval fields")
            nonce, issued, expires = approval
            if type(issued) is not int or type(expires) is not int:
                raise ValueError("invalid approval clock")
            self._clock(issued)
            self._clock(expires)
            if not 0 < expires - issued <= 300000:
                raise ValueError("invalid approval validity window")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = self._clock(now_ms)
            if approval is not None:
                if not issued <= now < expires:
                    raise ValueError("approval outside validity window")
                if db.execute("SELECT 1 FROM approval_nonces WHERE nonce=?", (nonce,)).fetchone():
                    raise ValueError("approval replay rejected")
            row = db.execute("SELECT generation, deadline_ms, state FROM claims WHERE task_id=?",
                             (task_id,)).fetchone()
            binding = db.execute("SELECT digest FROM task_bindings WHERE task_id=?",
                                 (task_id,)).fetchone()
            # Never downgrade a task that has been admitted by an approval.
            # Nor silently upgrade an existing unsigned identity into the
            # approved lifecycle, even if its digest happens to match.
            if row is not None:
                previously_approved = db.execute(
                    "SELECT 1 FROM approval_nonces WHERE task_id=? LIMIT 1", (task_id,)
                ).fetchone() is not None
                if previously_approved != (approval is not None):
                    raise ValueError("task approval policy mismatch")
            if binding is not None and binding[0] != task_digest:
                raise ValueError("task identity mismatch")
            if row is not None and binding is None and task_digest is not None:
                raise ValueError("legacy unbound task ID cannot be reused")
            if row is not None and (row[2] == "completed" or row[1] > now):
                db.rollback()
                return None
            generation = row[0] + 1 if row else 1
            db.execute("""INSERT INTO claims(task_id,owner,generation,deadline_ms,state,result)
                          VALUES(?,?,?,?,'claimed',NULL)
                          ON CONFLICT(task_id) DO UPDATE SET owner=excluded.owner,
                          generation=excluded.generation, deadline_ms=excluded.deadline_ms,
                          state='claimed', result=NULL""",
                       (task_id, owner, generation, now + lease_ms))
            if row is None and task_digest is not None:
                db.execute("INSERT INTO task_bindings(task_id,digest) VALUES(?,?)",
                           (task_id, task_digest))
            if approval is not None:
                db.execute("INSERT INTO approval_nonces VALUES(?,?,?,?,?)",
                           (nonce, task_id, task_digest, owner, now))
            db.commit()
            return generation

    @staticmethod
    def _clock(now_ms):
        now = int(time.time() * 1000) if now_ms is None else now_ms
        if not isinstance(now, int) or isinstance(now, bool) or now < 0 or now > 9223372036851175807:
            raise ValueError("invalid clock")
        return now

    def renew(self, task_id, owner, generation, lease_ms, now_ms=None):
        self._validate(task_id, owner)
        if not isinstance(generation, int) or isinstance(generation, bool) or generation < 1:
            raise ValueError("invalid generation")
        if not isinstance(lease_ms, int) or isinstance(lease_ms, bool) or not 1 <= lease_ms <= 3600000:
            raise ValueError("invalid lease")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # Sample the real clock only after acquiring the write lock.
            now = self._clock(now_ms)
            cursor = db.execute("""UPDATE claims SET deadline_ms=?
                WHERE task_id=? AND owner=? AND generation=? AND state='claimed'
                AND deadline_ms>?""", (now + lease_ms, task_id, owner, generation, now))
            return cursor.rowcount == 1

    def complete(self, task_id, owner, generation, result, now_ms=None):
        self._validate(task_id, owner)
        if not isinstance(generation, int) or isinstance(generation, bool) or generation < 1:
            raise ValueError("invalid generation")
        if not isinstance(result, str) or len(result.encode("utf-8")) > 65536:
            raise ValueError("invalid result")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # Sample the real clock only after acquiring the write lock.
            now = self._clock(now_ms)
            cursor = db.execute("""UPDATE claims SET state='completed', result=?
                WHERE task_id=? AND owner=? AND generation=? AND state='claimed'
                AND deadline_ms>?""", (result, task_id, owner, generation, now))
            return cursor.rowcount == 1

    def status(self, task_id):
        with closing(self._connect()) as db, db:
            row = db.execute("""SELECT owner,generation,deadline_ms,state,result
                                FROM claims WHERE task_id=?""", (task_id,)).fetchone()
            return dict(zip(("owner","generation","deadline_ms","state","result"), row)) if row else None
