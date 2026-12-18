"""Read-only runtime evidence acceptance policy, tested without Docker."""
import os
import unittest
from unittest.mock import patch
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
import runtime_evidence


class EvidenceTests(unittest.TestCase):
    def test_requires_disposable_project(self):
        with self.assertRaises(ValueError): runtime_evidence.inspect('bookroom-production')

    def test_requires_independent_daemon_attestation(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError): runtime_evidence.inspect('bookroom-acceptance-test')

    @patch('runtime_evidence.subprocess.run')
    def test_missing_containers_rejected(self, run):
        run.return_value.stdout = ''
        with patch.dict(os.environ, {'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED':'YES'}):
            with self.assertRaises(RuntimeError): runtime_evidence.inspect('bookroom-acceptance-test')


if __name__ == '__main__': unittest.main()
