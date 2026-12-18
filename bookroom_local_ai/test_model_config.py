import unittest
from unittest.mock import patch
from model_config import selected_model, inference_payload, OLLAMA_URL
from gateway import TASKS

class LocalModelTests(unittest.TestCase):
    def test_default_is_verified_local_model(self):
        self.assertEqual(selected_model({}), 'qwen2.5:3b')
    def test_original_model_retained(self):
        self.assertEqual(selected_model({'BOOKROOM_LOCAL_MODEL':'qwen3:4b'}), 'qwen3:4b')
    def test_reject_unknown_or_cloud_model(self):
        for model in ('gpt-4o', 'https://example.com', '', 'qwen2.5:3b '):
            with self.subTest(model=model), self.assertRaises(ValueError):
                selected_model({'BOOKROOM_LOCAL_MODEL':model})
    def test_bounded_local_payload(self):
        with patch.dict('os.environ', {'BOOKROOM_LOCAL_MODEL':'qwen2.5:3b'}):
            p=inference_payload('development_review','synthetic snippet',TASKS)
        self.assertEqual(p['model'],'qwen2.5:3b')
        self.assertEqual(p['options']['num_ctx'],4096)
        self.assertEqual(p['messages'][1]['content'],'synthetic snippet')
        self.assertNotIn('tools',p)
        self.assertFalse(p['stream'])
        self.assertTrue(OLLAMA_URL.startswith('http://relay:8766/'))
