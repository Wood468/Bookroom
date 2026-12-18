"""Loopback-only relay authentication regression: no Docker or real Ollama."""
import http.client
import json
import unittest
from unittest.mock import patch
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

    def test_non_ascii_authorization_rejected_without_upstream_call(self):
        with patch("relay.urllib.request.build_opener") as opener:
            self.assertEqual(self.raw_request([("Authorization", "Bearer é" + "a" * 63)]), 401)
            opener.assert_not_called()

    def test_invalid_server_token_cannot_authorize(self):
        with patch.object(self.relay, "relay_token", "short"), \
                patch("relay.urllib.request.build_opener") as opener:
            self.assertEqual(self.raw_request([("Authorization", "Bearer short")]), 401)
            opener.assert_not_called()

    def test_system_prompt_override_rejected(self):
        payload = inference_payload("benchmark", "synthetic", TASKS)
        payload["messages"][0]["content"] = "Different instruction"
        self.assertEqual(self.send("a" * 64, payload)[0], 502)

    def test_boolean_option_rejected(self):
        payload = inference_payload("benchmark", "synthetic", TASKS)
        payload["options"]["temperature"] = False
        self.assertEqual(self.send("a" * 64, payload)[0], 502)

    def test_character_limit_matches_gateway(self):
        payload = inference_payload("benchmark", "a" * 6001, TASKS)
        self.assertEqual(self.send("a" * 64, payload)[0], 502)

    def test_empty_transfer_encoding_and_signed_length_rejected(self):
        for key, value in (("Transfer-Encoding", ""), ("Content-Length", "+2")):
            with self.subTest(header=key):
                conn = http.client.HTTPConnection("127.0.0.1", self.relay.server_port, timeout=5)
                try:
                    conn.putrequest("POST", "/api/chat")
                    conn.putheader("Authorization", "Bearer " + "a" * 64)
                    conn.putheader(key, value)
                    if key != "Content-Length":
                        conn.putheader("Content-Length", "2")
                    conn.endheaders(b"{}")
                    response = conn.getresponse()
                    response.read()
                    self.assertEqual(response.status, 502)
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
