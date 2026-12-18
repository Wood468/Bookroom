"""Synthetic offline tests for CircleCI evidence archive verification."""
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
from verify_circleci_archive import verify_archive

SHA = 'a' * 40

class CircleCIArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'evidence.zip'
        self.files = {
            'commit.txt': (SHA + '\n').encode(),
            'tracked-tree.txt': b'100644 blob abcdef\tfile.py\n',
            'compile.txt': b'',
            'regression.txt': b'Ran 125 tests in 1.0s\n\nOK\n',
        }

    def write(self, extra=None):
        files = dict(self.files)
        if extra:
            files.update(extra)
        files['SHA256SUMS'] = ''.join(
            hashlib.sha256(v).hexdigest() + '  ' + k + '\n'
            for k, v in self.files.items()).encode()
        with zipfile.ZipFile(self.path, 'w') as z:
            for name, data in files.items():
                z.writestr(name, data)

    def test_valid_archive(self):
        self.write()
        self.assertEqual(verify_archive(self.path, SHA)['tests'], 125)

    def test_reject_tampered_archive(self):
        self.write({'commit.txt': b'b' * 40})
        with self.assertRaises(ValueError):
            verify_archive(self.path, SHA)

    def test_reject_extra_entry(self):
        self.write({'unexpected.txt': b'x'})
        with self.assertRaises(ValueError):
            verify_archive(self.path, SHA)

    def test_reject_traversal_entry(self):
        self.write({'../unexpected': b'x'})
        with self.assertRaises(ValueError):
            verify_archive(self.path, SHA)

    def test_reject_wrong_commit(self):
        self.write()
        with self.assertRaises(ValueError):
            verify_archive(self.path, 'b' * 40)

if __name__ == '__main__':
    unittest.main()
