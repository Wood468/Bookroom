"""Offline artifact verifier tests using synthetic evidence only."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
from verify_ci_evidence import verify

SHA = 'a' * 40

class CIEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        files = {
            'commit.txt': SHA + '\n',
            'tracked-tree.txt': '100644 blob ' + 'b'*40 + '\tbookroom_local_ai/entrypoint.py\n',
            'compile.txt': '',
            'regression.txt': 'Ran 94 tests in 1.0s\n\nOK\n',
        }
        for name, value in files.items():
            (self.root / name).write_text(value)
        self.write_manifest(files)
    def write_manifest(self, files):
        lines = []
        for name in files:
            digest = hashlib.sha256((self.root / name).read_bytes()).hexdigest()
            lines.append(digest + '  ' + name)
        (self.root / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')
    def test_valid_evidence(self):
        self.assertEqual(verify(self.root, SHA)['tests'], 94)
    def test_reject_tampered_log(self):
        (self.root / 'regression.txt').write_text('Ran 94 tests\nFAILED\n')
        with self.assertRaises(ValueError): verify(self.root, SHA)
    def test_reject_wrong_commit(self):
        with self.assertRaises(ValueError): verify(self.root, 'c'*40)
    def test_reject_duplicate_manifest_entry(self):
        with (self.root / 'SHA256SUMS').open('a') as output:
            output.write((self.root / 'SHA256SUMS').read_text().splitlines()[0] + '\n')
        with self.assertRaises(ValueError): verify(self.root, SHA)

if __name__ == '__main__':
    unittest.main()
