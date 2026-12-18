"""Offline verification of downloaded CircleCI evidence. No network or Docker access."""
import hashlib
import re
import sys
from pathlib import Path

FILES = ('commit.txt', 'tracked-tree.txt', 'compile.txt', 'regression.txt')
LINE = re.compile(r'^([a-f0-9]{64})  ([a-z-]+\\.txt)$')
COUNT = re.compile(r'Ran (\\d+) tests')

def verify(folder, expected_sha, minimum=94):
    folder = Path(folder)
    if not re.fullmatch(r'[0-9a-f]{40}', expected_sha):
        raise ValueError('expected public commit must be a full SHA')
    manifest = (folder / 'SHA256SUMS').read_text(encoding='ascii').splitlines()
    observed = {}
    for line in manifest:
        match = LINE.fullmatch(line)
        if not match or match[2] not in FILES or match[2] in observed:
            raise ValueError('unexpected, duplicate, or invalid manifest entry')
        observed[match[2]] = match[1]
    if set(observed) != set(FILES):
        raise ValueError('incomplete evidence manifest')
    for name, digest in observed.items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError('evidence digest mismatch: ' + name)
    if (folder / 'commit.txt').read_text().strip() != expected_sha:
        raise ValueError('checkout commit mismatch')
    tree = (folder / 'tracked-tree.txt').read_text()
    if not tree.strip() or 'blob ' not in tree:
        raise ValueError('missing tracked source tree')
    log = (folder / 'regression.txt').read_text()
    counts = COUNT.findall(log)
    if len(counts) != 1 or int(counts[0]) < minimum or '\\nOK\\n' not in log:
        raise ValueError('regression result missing or below threshold')
    return {'commit': expected_sha, 'tests': int(counts[0]), 'sha256_verified': True}

if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: verify_ci_evidence.py ARTIFACT_DIRECTORY FULL_PUBLIC_COMMIT_SHA')
    print(verify(sys.argv[1], sys.argv[2]))
