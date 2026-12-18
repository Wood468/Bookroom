import unittest
from relay_response import validate_response


class ResponseBoundaryTests(unittest.TestCase):
    def test_valid_response_is_reduced_to_safe_fields(self):
        result = validate_response({'model': 'qwen3:4b', 'message': {'role': 'assistant', 'content': '{"ok":true}'}, 'done': True, 'total_duration': 1})
        self.assertEqual(result, {'message': {'role': 'assistant', 'content': '{"ok":true}'}, 'done': True})

    def test_tool_calls_rejected(self):
        with self.assertRaises(ValueError):
            validate_response({'message': {'role': 'assistant', 'content': '', 'tool_calls': []}, 'done': True})

    def test_unknown_top_level_rejected(self):
        with self.assertRaises(ValueError):
            validate_response({'message': {'role': 'assistant', 'content': 'ok'}, 'done': True, 'secret': 'no'})

    def test_incomplete_response_rejected(self):
        with self.assertRaises(ValueError):
            validate_response({'message': {'role': 'assistant', 'content': 'ok'}, 'done': False})

    def test_non_text_response_rejected(self):
        with self.assertRaises(ValueError):
            validate_response({'message': {'role': 'assistant', 'content': ['bad']}, 'done': True})

    def test_oversized_response_rejected(self):
        with self.assertRaises(ValueError):
            validate_response({'message': {'role': 'assistant', 'content': 'x' * 120001}, 'done': True})


if __name__ == '__main__':
    unittest.main()
