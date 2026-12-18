"""Verify a downloaded CircleCI artifact ZIP without extraction, network or Docker.

The archive is untrusted. Validate exact expected entries and pass bytes to the
existing independent evidence verifier in a private temporary directory.
"""
import sys
import tempfile
import zipfile
from pathlib import Path
from verify_ci_evidence import verify

EXPECTED = {'commit.txt', 'tracked-tree.txt', 'compile.txt', 'regression.txt', 'SHA256SUMS'}

def verify_archive(path, commit, minimum=125):
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) != len(EXPECTED):
            raise ValueError('unexpected archive entry count')
        names = [info.filename for info in infos]
        if set(names) != EXPECTED or len(set(names)) != len(names):
            raise ValueError('unexpected, missing or duplicate archive entries')
        if any(info.is_dir() or info.file_size > 2_000_000 or
               info.compress_size > 2_000_000 or
               ((info.external_attr >> 16) & 0o170000) == 0o120000
               for info in infos):
            raise ValueError('unsafe archive entry')
        with tempfile.TemporaryDirectory() as directory:
            for info in infos:
                data = archive.read(info)
                if len(data) != info.file_size:
                    raise ValueError('archive size mismatch')
                (Path(directory) / info.filename).write_bytes(data)
            return verify(directory, commit, minimum=minimum)

if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: verify_circleci_archive.py ARTIFACT.zip FULL_PUBLIC_COMMIT_SHA')
    print(verify_archive(sys.argv[1], sys.argv[2]))
