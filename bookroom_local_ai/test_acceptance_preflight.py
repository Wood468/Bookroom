"""Offline acceptance policy tests; no Docker daemon required."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
from security_preflight import validate_compose, validate_env

VALID = {'BOOKROOM_PYTHON_DIGEST': 'a' * 64,
         'BOOKROOM_RELAY_TOKEN': 'b' * 64,
         'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED': 'YES'}


class PreflightTests(unittest.TestCase):
    def test_valid_disposable_attestation(self):
        self.assertTrue(validate_env(VALID))

    def test_missing_attestation_fails_closed(self):
        for name in VALID:
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_env({k: v for k, v in VALID.items() if k != name})

    def test_bad_digest_and_token_rejected(self):
        for name in ('BOOKROOM_PYTHON_DIGEST', 'BOOKROOM_RELAY_TOKEN'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_env({**VALID, name: 'not-a-digest'})

    def test_compose_requires_digest_and_internal_networks(self):
        source = (Path(__file__).resolve().parent.parent / 'acceptance' / 'compose.yaml').read_text()
        self.assertTrue(validate_compose(source))
        with self.assertRaises(ValueError): validate_compose(source.replace('internal: true', 'internal: false', 1))
        with self.assertRaises(ValueError): validate_compose(source.replace('image: python@sha256:', 'image: python:3.12-slim #', 1))

    def test_compose_rejects_missing_no_new_privileges(self):
        source = (Path(__file__).resolve().parent.parent / 'acceptance' / 'compose.yaml').read_text()
        self.assertTrue(validate_compose(source))
        with self.assertRaises(ValueError):
            validate_compose(source.replace('security_opt: [no-new-privileges:true]', 'security_opt: []', 1))

    def test_compose_forbids_host_socket_and_ports(self):
        source = (Path(__file__).resolve().parent.parent / 'acceptance' / 'compose.yaml').read_text()
        for bad in ('ports:', 'docker.sock', 'network_mode: host'):
            with self.subTest(bad=bad), self.assertRaises(ValueError): validate_compose(source + '\n' + bad)


if __name__ == '__main__': unittest.main()
