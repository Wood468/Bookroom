import unittest
from unittest.mock import patch

from gateway import TASKS
from model_config import inference_payload
from relay import relay_payload
from relay_response import validate_response


class Qwen3BoundaryTests(unittest.TestCase):
    def test_qwen3_requires_explicit_disabled_thinking(self):
        with patch.dict("os.environ", {"BOOKROOM_LOCAL_MODEL": "qwen3:4b"}):
            payload = inference_payload("benchmark", "synthetic", TASKS)
        self.assertIs(payload["think"], False)
        self.assertEqual(relay_payload(payload), payload)
        for val in (True, 0, "false", None):
            with self.assertRaises(ValueError):
                relay_payload({**payload, "think": val})
        payload.pop("think")
        with self.assertRaises(ValueError):
            relay_payload(payload)

    def test_qwen25_cannot_add_thinking_override(self):
        with patch.dict("os.environ", {"BOOKROOM_LOCAL_MODEL": "qwen2.5:3b"}):
            payload = inference_payload("benchmark", "synthetic", TASKS)
        with self.assertRaises(ValueError):
            relay_payload({**payload, "think": False})

    def response(self):
        return {"model": "qwen3:4b", "message": {"role": "assistant", "content": "{}"},
                "done": True, "eval_count": 10, "eval_duration": 1000000000}

    def test_metrics_survive_strict_response_boundary(self):
        output = validate_response(self.response(), expected_model="qwen3:4b")
        self.assertEqual(output["eval_count"], 10)
        self.assertEqual(output["eval_duration"], 1000000000)
        self.assertNotIn("model", output)

    def test_wrong_model_and_invalid_metric_pairs_rejected(self):
        for overrides in ({"model": "qwen2.5:3b"}, {"eval_count": True}, {"eval_count": -1},
                          {"eval_count": 2**63}, {"eval_duration": 0}, {"eval_duration": "100"}):
            with self.assertRaises(ValueError):
                validate_response({**self.response(), **overrides}, expected_model="qwen3:4b")
        incomplete = self.response()
        incomplete.pop("eval_duration")
        with self.assertRaises(ValueError):
            validate_response(incomplete, expected_model="qwen3:4b")
