"""Static Dockerfile policy: never starts containers or touches production."""
import unittest
from pathlib import Path

DOCKERFILE = Path(__file__).with_name('Dockerfile')

class DockerfilePolicyTests(unittest.TestCase):
    def test_base_requires_verified_digest(self):
        source = DOCKERFILE.read_text()
        self.assertIn('ARG PYTHON_BASE_DIGEST', source)
        self.assertIn('FROM python@sha256:${PYTHON_BASE_DIGEST}', source)
        self.assertNotIn('FROM python:3.12-slim', source)

    def test_build_does_not_run_incomplete_unit_suite(self):
        source = DOCKERFILE.read_text()
        self.assertNotIn('unittest discover', source)
        self.assertNotIn('COPY test*.py', source)
        self.assertIn('python -m compileall -q /app', source)

    def test_unconditional_entrypoint_hold_retained(self):
        source = DOCKERFILE.read_text()
        entrypoint = Path(__file__).with_name('entrypoint.py').read_text()
        self.assertIn('CMD ["python", "-u", "/app/entrypoint.py"]', source)
        self.assertIn("raise SystemExit('Security acceptance hold:", entrypoint)

if __name__ == '__main__':
    unittest.main()
