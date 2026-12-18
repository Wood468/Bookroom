"""Restricted offline task lifecycle, intentionally disconnected from executors.

The caller supplies an existing ClaimStore and an explicitly approved pure
function. No task runner, subprocess, network, or deployment integration.
"""
import json
import hashlib

TASK_TYPES = frozenset({'author_review', 'series_review', 'development_review', 'benchmark'})


def validate_task(task):
    if not isinstance(task, dict) or set(task) != {'id', 'type', 'input'}:
        raise ValueError('invalid task shape')
    if not isinstance(task['id'], str) or not 0 < len(task['id']) <= 128:
        raise ValueError('invalid task ID')
    if not isinstance(task['type'], str) or task['type'] not in TASK_TYPES:
        raise ValueError('unsupported task type')
    data = task['input']
    if not isinstance(data, str) or len(data) > 6000 or len(data.encode('utf-8')) > 12000:
        raise ValueError('invalid task input')
    return task


def task_digest(task):
    validate_task(task)
    canonical = json.dumps({'type': task['type'], 'input': task['input']},
                           sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class OfflineLifecycle:
    def __init__(self, store, evaluator):
        if not callable(evaluator):
            raise TypeError('explicit evaluator required')
        self.store = store
        self.evaluator = evaluator

    def run(self, task, owner, lease_ms=30000, now_ms=None):
        # Bind and execute one immutable snapshot, even if the caller or
        # evaluator mutates the original mapping.
        if not isinstance(task, dict):
            raise ValueError('invalid task shape')
        snapshot = dict(task)
        validate_task(snapshot)
        task_id, kind, data = snapshot['id'], snapshot['type'], snapshot['input']
        generation = self.store.claim(task_id, owner, lease_ms, now_ms=now_ms,
                                      task_digest=task_digest(snapshot))
        if generation is None:
            return {'state': 'unavailable'}
        # Failed evaluation leaves a lease for expiry/recovery. Completion
        # uses a fenced generation to prevent stale worker writes.
        result = self.evaluator(kind, data)
        if not isinstance(result, dict):
            raise ValueError('evaluator must return an object')
        encoded = json.dumps(result, allow_nan=False, sort_keys=True, separators=(',', ':'))
        if len(encoded.encode('utf-8')) > 65536:
            raise ValueError('oversized result')
        committed = self.store.complete(task_id, owner, generation, encoded, now_ms=now_ms)
        return {'state': 'completed' if committed else 'stale', 'generation': generation}
