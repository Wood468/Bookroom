"""Extra fail-closed tests for disposable Docker evidence; no Docker daemon used."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
import runtime_evidence
from test_runtime_evidence_full import fixture, PROJECT


class AdditionalRuntimeEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.containers = [fixture(s) for s in ('relay', 'ollama', 'probe')]
        self.env = patch.dict(os.environ, {'BOOKROOM_DISPOSABLE_DAEMON_VERIFIED': 'YES'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ps = patch.object(runtime_evidence.subprocess, 'run')
        self.run = self.ps.start()
        self.addCleanup(self.ps.stop)
        self.run.return_value.stdout = ''.join(c['Id'] + '\n' for c in self.containers)
        self.dj = patch.object(runtime_evidence, 'docker_json', side_effect=self.fake_docker)
        self.dj.start()
        self.addCleanup(self.dj.stop)

    def fake_docker(self, *args):
        if args[0] == 'inspect':
            return self.containers
        if args[:2] == ('network', 'inspect'):
            return [{'Id': args[2], 'Internal': True, 'Driver': 'bridge',
                     'Labels': {'com.docker.compose.project': PROJECT}}]
        raise AssertionError(args)

    def assert_rejected(self):
        with self.assertRaises(RuntimeError):
            runtime_evidence.inspect(PROJECT)

    def test_reject_host_pid_namespace(self):
        self.containers[0]['HostConfig']['PidMode'] = 'host'
        self.assert_rejected()

    def test_reject_writable_rootfs(self):
        self.containers[0]['HostConfig']['ReadonlyRootfs'] = False
        self.assert_rejected()

    def test_reject_missing_capability_drop(self):
        self.containers[0]['HostConfig']['CapDrop'] = []
        self.assert_rejected()

    def test_reject_duplicate_container_query(self):
        self.run.return_value.stdout = self.containers[0]['Id'] + '\n' + self.containers[0]['Id'] + '\n' + self.containers[2]['Id'] + '\n'
        self.assert_rejected()

    def test_reject_extra_container_query(self):
        self.run.return_value.stdout += 'foreign-container-id\n'
        self.assert_rejected()

    def test_reject_wrong_container_project_label(self):
        self.containers[0]['Config']['Labels']['com.docker.compose.project'] = 'foreign'
        self.assert_rejected()


if __name__ == '__main__':
    unittest.main()
