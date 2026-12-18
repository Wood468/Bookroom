import unittest
from unittest.mock import patch
from model_config import selected_model, inference_payload, OLLAMA_URL

class ModelSelectionTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(selected_model({}), 'qwen2.5:3b')
    def test_allowlisted_alternative(self):
        self.assertEqual(selected_model({'BOOKROOM_LOCAL_MODEL': 'qwen3:4b'}), 'qwen3:4b')
    def test_cloud_and_unknown_models_rejected(self):
        for value in ('gpt-4o', 'https://example.com', '', 'qwen2.5:3b '):
            with self.subTest(value=value), self.assertRaises(ValueError):
                selected_model({'BOOKROOM_LOCAL_MODEL': value})
    def test_bounded_payload_without_tools(self):
        with patch.dict('os.environ', {'BOOKROOM_LOCAL_MODEL': 'qwen3:4b'}):
            result = inference_payload('development_review', 'synthetic', {'development_review': 'Review only.'})
        self.assertEqual(result['model'], 'qwen3:4b')
        self.assertEqual(result['options'], {'num_ctx': 4096, 'num_predict': 512, 'temperature': 0})
        self.assertEqual(result['messages'][1], {'role': 'user', 'content': 'synthetic'})
        self.assertNotIn('tools', result)
        self.assertFalse(result['stream'])
        self.assertEqual(OLLAMA_URL, 'http://relay:8766/api/chat')
