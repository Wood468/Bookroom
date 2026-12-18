"""Offline independent check of a redacted role-runtime envelope."""
import argparse
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from role_runtime import verify
from runtime_manifest import read_key, strict_loads


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence", "key-file", "commit", "run-id", "project", "digest", "image-id", "uid-plan-json", "authority-pin", "recipient-pin"):
        p.add_argument("--" + name, required=True)
    a = p.parse_args()
    with Path(a.evidence).open("rb") as f:
        raw = f.read(65537)
    if len(raw) > 65536:
        raise ValueError("role evidence exceeds bound")
    verify(strict_loads(raw), key=read_key(a.key_file), commit=a.commit, run_id=a.run_id,
           project=a.project, digest=a.digest, image_id=a.image_id, plan=strict_loads(a.uid_plan_json),
           authority_pin=a.authority_pin, recipient_pin=a.recipient_pin)
    print("Authenticated commit-bound disposable role evidence; independent host review still required")


if __name__ == "__main__":
    main()
