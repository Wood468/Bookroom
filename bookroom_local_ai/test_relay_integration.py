"""Loopback-only synthetic HTTP integration; no Docker or real Ollama."""
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest.mock import patch
import relay
import synthetic_ollama
from gateway import TASKS
from model_config import inference_payload


class LoopbackRelayIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = ThreadingHTTPServer(('127.0.0.1', 0), synthetic_ollama.Handler)
        cls.relay = ThreadingHTTPServer(('127.0.0.1', 0), relay.RelayHandler)
        cls.relay.relay_token = 'a' * 64
        cls.threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (cls.upstream, cls.relay)]
        for t in cls.threads: t.start()
        cls.patch = patch.object(relay, 'UPSTREAM', 'http://127.0.0.1:%d/api/chat' % cls.upstream.server_port)
        cls.patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.patch.stop()
        for server in (cls.relay, cls.upstream):
            server.shutdown()
            server.server_close()
        for t in cls.threads: t.join(timeout=2)

    def send(self, token, payload=None):
        if payload is None:
            payload = inference_payload('benchmark', 'synthetic', TASKS)
        request = urllib.request.Request('http://127.0.0.1:%d/api/chat' % self.relay.server_port,
            data=json.dumps(payload).encode(), headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_production_relay_has_bounded_worker_pool(self):
        self.assertEqual(relay.BoundedServer.slots._value, 8)
        self.assertIn('settimeout', relay.RelayHandler.setup.__code__.co_names)

    def test_malformed_model_type_rejected(self):
        payload = inference_payload('benchmark', 'synthetic', TASKS)
        payload['model'] = []
        self.assertEqual(self.send('a' * 64, payload)[0], 502)

    def test_valid_authenticated_synthetic_response(self):
        status, result = self.send('a' * 64)
        self.assertEqual(status, 200)
        self.assertTrue(result['done'])
        self.assertEqual(json.loads(result['message']['content']), {'status': 'ok'})

    def test_invalid_token_rejected(self):
        self.assertEqual(self.send('b' * 64)[0], 401)

    def test_upstream_failure_and_recovery(self):
        # Simulates a stopped upstream and its restart without real Ollama.
        with patch.object(relay, 'UPSTREAM', 'http://127.0.0.1:1/api/chat'):
            self.assertEqual(self.send('a' * 64)[0], 502)
        status, result = self.send('a' * 64)
        self.assertEqual(status, 200)
        self.assertTrue(result['done'])

    def test_relay_rejects_duplicate_authorization_headers(self):
        import http.client
        conn = http.client.HTTPConnection('127.0.0.1', self.relay.server_port, timeout=5)
        try:
            conn.putrequest('POST', '/api/chat')
            conn.putheader('Authorization', 'Bearer ' + 'a' * 64)
            conn.putheader('Authorization', 'Bearer ' + 'a' * 64)
            body = json.dumps(inference_payload('benchmark', 'synthetic', TASKS)).encode()
            conn.putheader('Content-Length', str(len(body)))
            conn.endheaders(body)
            self.assertEqual(conn.getresponse().status, 401)
        finally:
            conn.close()

    def test_tool_call_payload_rejected(self):
        payload = inference_payload('benchmark', 'synthetic', TASKS)
        payload['tools'] = []
        self.assertEqual(self.send('a' * 64, payload)[0], 502)


if __name__ == '__main__': unittest.main()
