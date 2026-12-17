"""Offline GitHub task envelopes and benchmark summaries. No network or execution."""
import hashlib
import json
import math
import re
from gateway import TASKS, validate_output

def task_envelope(issue, commit, task, data):
    if not isinstance(issue, str) or not re.fullmatch(r"https://github.com/Wood468/Bookroom/issues/[1-9][0-9]*", issue):
        raise ValueError("untrusted task repository")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("immutable commit required")
    if not isinstance(task, str) or task not in TASKS:
        raise ValueError("unsupported task")
    if not isinstance(data, str) or len(data)>6000 or len(data.encode("utf-8"))>12000:
        raise ValueError("invalid input")
    payload = dict(issue=issue, commit=commit, task=task, data=data)
    identity = hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return dict(payload, task_id=identity, status="pending_review", paid_fallback=False)

def benchmark_summary(samples):
    """Summarise measured results only; this does not call or start a model."""
    if not isinstance(samples,list) or not samples:
        raise ValueError("measured samples required")
    timings=[]
    rates=[]
    for sample in samples:
        validate_output("benchmark",sample["output"])
        seconds=sample["seconds"]
        count=sample["eval_count"]
        duration=sample["eval_duration"]
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in (seconds,count,duration)):
            raise ValueError("invalid measurement")
        if seconds<=0 or type(count) is not int or count<=0 or duration<=0:
            raise ValueError("invalid measurement")
        timings.append(seconds)
        rates.append(count*1e9/duration)
    return dict(samples=len(samples), min_seconds=min(timings), max_seconds=max(timings),
                mean_seconds=sum(timings)/len(timings), mean_tokens_per_second=sum(rates)/len(rates))
