"""Read-only immutable GitHub task intake for the reviewed Bookroom repository.

No automatic polling, repository writes, live startup, or arbitrary URL fetch.
The caller must independently approve the exact commit, blob and task digest.
"""
import base64
import hashlib
import json
import re
import urllib.request

from gateway import NoRedirect, strict_json
from offline_lifecycle import validate_task, task_digest

REPO = "Wood468/Bookroom"
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
TASK_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
MAX_RAW = 32768
MAX_RESPONSE = 65536


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")


def validate_origin(origin):
    if not isinstance(origin, dict) or set(origin) != {"repo", "commit", "blob", "path"}:
        raise ValueError("invalid GitHub task origin")
    if origin["repo"] != REPO:
        raise ValueError("repository not allowlisted")
    if any(not isinstance(origin[k], str) or HEX40.fullmatch(origin[k]) is None for k in ("commit", "blob")):
        raise ValueError("full immutable commit and blob identities required")
    path = origin["path"]
    if not isinstance(path, str) or not re.fullmatch(r"bookroom_tasks/[a-z0-9][a-z0-9-]{0,63}\.json", path):
        raise ValueError("approved task path required")
    return dict(origin)


def blob_hash(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\x00" + raw).hexdigest()


def decode_contents(response, origin):
    origin = validate_origin(origin)
    if (not isinstance(response, dict) or response.get("type") != "file"
            or response.get("encoding") != "base64" or response.get("path") != origin["path"]
            or response.get("sha") != origin["blob"]):
        raise ValueError("GitHub file identity mismatch")
    encoded = response.get("content")
    size = response.get("size")
    if (not isinstance(encoded, str) or len(encoded) > MAX_RESPONSE or
            type(size) is not int or not 0 < size <= MAX_RAW):
        raise ValueError("invalid GitHub task size")
    raw = base64.b64decode(encoded.replace("\r", "").replace("\n", ""), validate=True)
    if len(raw) != size or blob_hash(raw) != origin["blob"]:
        raise ValueError("GitHub task bytes do not match approved blob")
    task = validate_task(strict_json(raw))
    if not TASK_ID.fullmatch(task["id"]) or origin["path"] != "bookroom_tasks/" + task["id"] + ".json":
        raise ValueError("task ID and immutable source path mismatch")
    return task


def fetch_task(origin, token):
    """Explicit approved read only. Token scope must be independently restricted."""
    origin = validate_origin(origin)
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_]{20,512}", token):
        raise ValueError("dedicated GitHub read-only token required")
    url = ("https://api.github.com/repos/" + REPO + "/contents/" +
           origin["path"] + "?ref=" + origin["commit"])
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Bookroom-Restricted-Task-Intake",
    }, method="GET")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=10) as response:
        if response.status != 200:
            raise ValueError("GitHub task request failed")
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError("oversized GitHub task response")
    return decode_contents(strict_json(raw), origin)


def bound_digest(task, origin):
    """Distinct identity namespace: same payload from another commit is not interchangeable."""
    return hashlib.sha256(b"bookroom-github-task-v1\x00" + canonical({
        "task_digest": task_digest(task), "origin": validate_origin(origin)})).hexdigest()
