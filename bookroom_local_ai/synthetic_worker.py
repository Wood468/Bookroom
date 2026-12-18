"""Fixed, non-network synthetic evaluator for disposable worker acceptance."""
import json
import sys


def main():
    raw = sys.stdin.buffer.read(32769)
    if len(raw) > 32768:
        raise ValueError("oversized synthetic request")
    obj = json.loads(raw)
    if (not isinstance(obj, dict) or set(obj) != {"kind", "data"}
            or obj["kind"] not in ("benchmark", "author_review", "series_review", "development_review")
            or not isinstance(obj["data"], str) or len(obj["data"]) > 6000
            or len(obj["data"].encode("utf-8")) > 12000):
        raise ValueError("invalid synthetic request")
    # User-supplied text never becomes a command, URL or file path.
    result = {"status": "ok"} if obj["kind"] == "benchmark" else {"suggestions": []}
    sys.stdout.write(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
