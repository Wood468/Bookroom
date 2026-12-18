"""Purely offline synthetic blob reconciliation acceptance tests."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
from reconcile_public_blobs import git_blob_sha, reconcile

class ReconcilePublicBlobsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.local, self.public = root/'local.py', root/'public.py'
        self.local.write_bytes(b'old\n')
        self.public.write_bytes(b'new\n')
        self.sha = git_blob_sha(b'new\n')

    def test_dry_run_does_not_mutate(self):
        self.assertFalse(reconcile(self.local, self.public, self.sha)['matched'])
        self.assertEqual(self.local.read_bytes(), b'old\n')

    def test_apply_creates_backup_and_matches(self):
        result = reconcile(self.local, self.public, self.sha, apply=True)
        self.assertTrue(result['matched'])
        self.assertEqual(self.local.read_bytes(), b'new\n')
        self.assertEqual(Path(result['backup']).read_bytes(), b'old\n')

    def test_reject_wrong_public_blob(self):
        with self.assertRaises(ValueError):
            reconcile(self.local, self.public, git_blob_sha(b'other'), apply=True)
        self.assertEqual(self.local.read_bytes(), b'old\n')

    def test_reject_symlink(self):
        link = self.local.with_name('link.py')
        link.symlink_to(self.local)
        with self.assertRaises(ValueError):
            reconcile(link, self.public, self.sha, apply=True)

    def test_idempotent_when_matched(self):
        self.local.write_bytes(b'new\n')
        self.assertFalse(reconcile(self.local, self.public, self.sha, apply=True)['applied'])

if __name__ == '__main__':
    unittest.main()
