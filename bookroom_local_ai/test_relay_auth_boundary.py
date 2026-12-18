"""Loopback-only relay authentication regression: no Docker or real Ollama."""
import http.client
import json
import unittest
from test_relay_integration import LoopbackRelayIntegration
from model_config import inference_payload
from gateway import TASKS


class RelayAuthenticationBoundaryTests(LoopbackRelayIntegration):
    def raw_request(self, headers):
        conn = http.client.HTTPConnection('127.0.0.1', self.relay.server_port, timeout=5)
        body = json.dumps(inference_payload('benchmark', 'synthetic', TASKS)).encode()
        try:
            conn.putrequest('POST', '/api/chat')
            for key, value in headers:
                conn.putheader(key, value)
            conn.putheader('Content-Length', str(len(body)))
            conn.endheaders(body)
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    def test_no_authorization_header(self):
        self.assertEqual(self.raw_request([]), 401)

    def test_basic_authorization_rejected(self):
        self.assertEqual(self.raw_request([('Authorization', 'Basic ' + 'a' * 64)]), 401)

    def test_wrong_bearer_case_rejected(self):
        self.assertEqual(self.raw_request([('Authorization', 'bearer ' + 'a' * 64)]), 401)

    def test_multiple_authorization_headers_rejected(self):
        self.assertEqual(self.raw_request([
            ('Authorization', 'Bearer ' + 'a' * 64),
            ('Authorization', 'Bearer ' + 'a' * 64)]), 401)

    def test_wrong_token_length_rejected(self):
        self.assertEqual(self.raw_request([('Authorization', 'Bearer ' + 'a' * 63)]), 401)


if __name__ == '__main__':
    unittest.main()
