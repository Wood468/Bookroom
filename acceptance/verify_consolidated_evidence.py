"""Independently verify consolidated disposable runtime evidence; no Docker."""
import argparse
import sys
from pathlib import Path
sys.dont_write_bytecode = True
from consolidated_runtime import verify
from runtime_manifest import read_key, strict_loads


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence","key-file","commit","run-id","project","digest","image-id","daemon-id","uid-plan-json","authority-pin","recipient-pin"):
        p.add_argument("--"+name, required=True)
    a = p.parse_args()
    with Path(a.evidence).open("rb") as f:
        raw = f.read(131073)
    if len(raw) > 131072:
        raise ValueError("consolidated evidence exceeds bound")
    verify(strict_loads(raw), key=read_key(a.key_file), commit=a.commit, run_id=a.run_id,
           project=a.project, digest=a.digest, image_id=a.image_id, daemon_id=a.daemon_id, plan=strict_loads(a.uid_plan_json),
           authority_pin=a.authority_pin, recipient_pin=a.recipient_pin)
    print("Consolidated synthetic evidence authenticated; independent host review and real benchmark remain required")


if __name__ == "__main__":
    main()
