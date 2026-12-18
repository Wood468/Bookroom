import os
import json
import subprocess
import unittest
from unittest.mock import patch
import gateway

class DeadlineTests(unittest.TestCase):
    @patch('gateway.subprocess.run', side_effect=subprocess.TimeoutExpired('worker',45))
    def test_absolute_deadline(self, run):
        with self.assertRaises(subprocess.TimeoutExpired):
            gateway.infer('benchmark','synthetic')
        self.assertEqual(run.call_args.kwargs['timeout'],45)

    @patch('gateway.subprocess.run')
    def test_transport_response(self, run):
        run.return_value=subprocess.CompletedProcess([],0,b'{"message":{"content":"{\\"status\\":\\"ok\\"}"}}',b'')
        result=gateway.infer('benchmark','synthetic')
        self.assertEqual(result['output'],{'status':'ok'})

    @patch('gateway.subprocess.run')
    def test_transport_receives_only_role_specific_token(self, run):
        run.return_value=subprocess.CompletedProcess([],0,json.dumps({"message":{"content":json.dumps({"status":"ok"})}}).encode(),b"")
        with patch.dict(os.environ, {'BOOKROOM_RELAY_TOKEN': 'a'*64, 'BOOKROOM_GATEWAY_TOKEN': 'b'*64,
                                     'GITHUB_TOKEN': 'synthetic-not-a-real-secret'}):
            gateway.infer('benchmark','synthetic')
        self.assertEqual(run.call_args.kwargs['env'], {'LANG': 'C.UTF-8', 'BOOKROOM_RELAY_TOKEN': 'a'*64})

    @patch('gateway.subprocess.run')
    def test_transport_rejects_failure(self, run):
        run.return_value=subprocess.CompletedProcess([],1,b'',b'secret')
        with self.assertRaises(ValueError): gateway.infer('benchmark','synthetic')

if __name__=='__main__': unittest.main()
