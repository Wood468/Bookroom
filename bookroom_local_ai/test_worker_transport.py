"""Real HTTP transport with loopback-only synthetic relay; no external services."""
import os
import unittest
from unittest.mock import patch
import urllib.error

import upstream_worker
from gateway import TASKS
from model_config import inference_payload
import test_relay_integration


class WorkerTransportTests(unittest.TestCase):
    setUpClass = classmethod(test_relay_integration.LoopbackRelayIntegration.setUpClass.__func__)
    tearDownClass = classmethod(test_relay_integration.LoopbackRelayIntegration.tearDownClass.__func__)
    def test_worker_uses_bearer_authenticated_http_route(self):
        url = 'http://127.0.0.1:%d/api/chat' % self.relay.server_port
        with patch.object(upstream_worker, 'OLLAMA_URL', url), patch.dict(os.environ, {'BOOKROOM_RELAY_TOKEN': 'a'*64}):
            response = upstream_worker.fetch(inference_payload('benchmark', 'synthetic', TASKS))
            self.assertTrue(response['done'])

    def test_worker_valid_format_wrong_token_rejected(self):
        url = 'http://127.0.0.1:%d/api/chat' % self.relay.server_port
        with patch.object(upstream_worker, 'OLLAMA_URL', url), patch.dict(os.environ, {'BOOKROOM_RELAY_TOKEN': 'b'*64}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                upstream_worker.fetch(inference_payload('benchmark', 'synthetic', TASKS))
            self.assertEqual(e.exception.code, 401)

    def test_missing_token_prevents_network(self):
        with patch.dict(os.environ, {'BOOKROOM_RELAY_TOKEN': ''}), patch('upstream_worker.urllib.request.build_opener') as opener:
            with self.assertRaises(ValueError):
                upstream_worker.fetch(inference_payload('benchmark', 'synthetic', TASKS))
            opener.assert_not_called()
