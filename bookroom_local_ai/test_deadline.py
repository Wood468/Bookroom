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
    def test_transport_rejects_failure(self, run):
        run.return_value=subprocess.CompletedProcess([],1,b'',b'secret')
        with self.assertRaises(ValueError): gateway.infer('benchmark','synthetic')

if __name__=='__main__': unittest.main()
