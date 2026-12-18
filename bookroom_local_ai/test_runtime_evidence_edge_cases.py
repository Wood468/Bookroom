"""Offline Docker metadata edge cases; no daemon, network, or production access."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'acceptance'))
import runtime_evidence
from test_runtime_evidence_full import fixture, PROJECT


class RuntimeEvidenceEdgeCases(unittest.TestCase):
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

    def reject(self):
        with self.assertRaises(RuntimeError):
            runtime_evidence.inspect(PROJECT)

    def test_reject_host_port_binding(self):
        self.containers[0]['HostConfig']['PortBindings'] = {
            '8766/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '8766'}]}
        self.reject()

    def test_reject_read_only_docker_socket_mount(self):
        self.containers[0]['Mounts'][0] = {
            'Source': '/var/run/docker.sock', 'Destination': '/socket', 'RW': False}
        self.reject()

    def test_reject_network_identity_reuse(self):
        self.containers[0]['NetworkSettings']['Networks'][PROJECT + '_upstream_net']['NetworkID'] = 'worker'
        self.reject()

    def test_reject_mixed_runtime_images(self):
        self.containers[1]['Image'] = 'sha256:' + 'b' * 64
        self.reject()

    def test_reject_unpinned_runtime_image_identity(self):
        self.containers[1]['Image'] = 'python:3.12'
        self.reject()

    def test_reject_missing_runtime_image_identity(self):
        self.containers[0]['Image'] = None
        self.reject()

    def test_reject_missing_network_identity(self):
        self.containers[0]['NetworkSettings']['Networks'][PROJECT + '_worker_net'].pop('NetworkID')
        with self.assertRaises((KeyError, RuntimeError)):
            runtime_evidence.inspect(PROJECT)

    def test_reject_network_inspect_empty_result(self):
        original = self.fake_docker
        def empty_network(*args):
            if args[:2] == ('network', 'inspect'):
                return []
            return original(*args)
        self.dj.stop()
        with patch.object(runtime_evidence, 'docker_json', side_effect=empty_network):
            with self.assertRaises((IndexError, RuntimeError)):
                runtime_evidence.inspect(PROJECT)
        self.dj.start()

    def test_reject_foreign_container_id(self):
        self.containers[1]['Id'] = 'foreign-container-id'
        self.reject()


if __name__ == '__main__':
    unittest.main()
