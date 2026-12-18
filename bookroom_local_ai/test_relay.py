import unittest
from unittest.mock import patch
from model_config import inference_payload
from gateway import TASKS
from relay import relay_payload
import upstream_worker

class RelayTests(unittest.TestCase):
    def setUp(self):
        self.payload = inference_payload('benchmark', 'synthetic', TASKS)

    def test_accept_restricted_request(self):
        self.assertIs(relay_payload(self.payload), self.payload)

    def test_all_restricted_task_instructions_accepted(self):
        for task in TASKS:
            with self.subTest(task=task):
                self.assertIsInstance(relay_payload(inference_payload(task, "synthetic", TASKS)), dict)

    def test_reject_extra_fields(self):
        self.payload['tools'] = [{'type':'function'}]
        with self.assertRaises(ValueError): relay_payload(self.payload)

    def test_reject_streaming(self):
        self.payload['stream'] = True
        with self.assertRaises(ValueError): relay_payload(self.payload)

    def test_reject_extra_messages(self):
        self.payload['messages'].append({'role':'assistant','content':'hello'})
        with self.assertRaises(ValueError): relay_payload(self.payload)

    def test_reject_context_expansion(self):
        self.payload['options']['num_ctx'] = 64000
        with self.assertRaises(ValueError): relay_payload(self.payload)

    @patch.dict('os.environ', {'BOOKROOM_RELAY_TOKEN':'bad'})
    def test_invalid_token_fails_closed(self):
        with self.assertRaises(ValueError): upstream_worker.fetch(self.payload)

if __name__ == '__main__': unittest.main()
